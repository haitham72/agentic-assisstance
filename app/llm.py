"""LM Studio client (httpx, one shared client). Never loads or unloads models.

The model list is read only by loaded_models(), which is called from GET /api/model and once
at the start of a bench run with models=null. ask() never calls it: the caller passes the
model name straight through to /v1/chat/completions.

Probe results against LM Studio (Qwen 3.5 4B and 9B, recorded in the Step 4 report):
- The Pydantic JSON schema ($defs/$ref, anyOf, const, discriminator) is accepted as-is.
- Thinking is ON by default. `reasoning_effort: "none"` turns it off (0 reasoning chars, ~1.5 s).
  "low"/"high", `chat_template_kwargs.enable_thinking` and "/no_think" in the prompt do nothing.
"""
import logging
import time

import httpx

from app import limits, settings

log = logging.getLogger("uvicorn.error")

BASE_URL = "http://127.0.0.1:1234"
_client = None


def client():
    global _client
    if _client is None:
        _client = httpx.Client(base_url=BASE_URL, timeout=120)
    return _client


class LLMError(Exception):
    """kind is 'timeout' or 'llm_error'."""
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def loaded_models():
    """Return (loaded_list, ok): ids with state 'loaded' and type llm or vlm, in server order."""
    try:
        r = client().get("/api/v0/models", timeout=3)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])
                if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")], True
    except Exception:
        return [], False


# The ONE place that maps a thinking mode to reasoning tokens.
THINKING_BUDGETS = {"instant": 0, "medium": 200, "high": 500}
MAX_BUDGET = 1000
ADAPTIVE_RETRY_BUDGET = THINKING_BUDGETS["medium"]


def resolve_thinking(value):
    """Mode name, int budget, "adaptive", or the old boolean -> int budget (or "adaptive")."""
    if value is None or value is False:
        return 0
    if value is True:                        # old tester page: true means high
        return THINKING_BUDGETS["high"]
    if isinstance(value, str):
        if value == "adaptive":
            return "adaptive"
        if value in THINKING_BUDGETS:
            return THINKING_BUDGETS[value]
        if value.isdigit():
            value = int(value)
        else:
            raise ValueError(f"unknown thinking mode {value!r}")
    if isinstance(value, int) and 0 <= value <= MAX_BUDGET:
        return value
    raise ValueError(f"thinking budget must be 0..{MAX_BUDGET}")


def budget_name(budget):
    for k, v in THINKING_BUDGETS.items():
        if v == budget:
            return k
    return str(budget)


def _body(messages, json_schema, max_tokens, model, think):
    body = {"model": model, "messages": messages, "temperature": 0, "seed": 42, "max_tokens": max_tokens,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "QuerySpec", "strict": True, "schema": json_schema}}}
    if not think:
        body["reasoning_effort"] = "none"       # the only switch that works on Qwen 3.5 (see module doc)
    return body


def _post(body, timeout):
    try:
        r = client().post("/v1/chat/completions", json=body, timeout=timeout)
    except httpx.TimeoutException:
        raise LLMError("timeout", f"timeout after {timeout}s")
    except httpx.HTTPError as e:
        raise LLMError("llm_error", f"LM Studio unreachable: {e}")
    if r.status_code != 200:
        raise LLMError("llm_error", f"LM Studio HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


def _stream_reasoning(body, budget, deadline):
    """Stream with thinking on; stop after `budget` reasoning tokens (one SSE delta ~ one token).
    Returns (reasoning_text, content_or_None, reasoning_tokens)."""
    import json as _j
    reasoning, content, n = [], [], 0
    body = {**body, "stream": True}
    try:
        with client().stream("POST", "/v1/chat/completions", json=body, timeout=max(1.0, deadline - time.perf_counter())) as r:
            if r.status_code != 200:
                raise LLMError("llm_error", f"LM Studio HTTP {r.status_code}: {r.read()[:300]!r}")
            for line in r.iter_lines():
                if time.perf_counter() > deadline:
                    raise LLMError("timeout", "timeout while streaming reasoning")
                if not line.startswith("data:") or line.strip() == "data: [DONE]":
                    continue
                delta = (_j.loads(line[5:]).get("choices") or [{}])[0].get("delta", {})
                if delta.get("reasoning_content"):
                    reasoning.append(delta["reasoning_content"])
                    n += 1
                    if n >= budget:
                        return "".join(reasoning), None, n          # closing the stream aborts generation
                if delta.get("content"):
                    content.append(delta["content"])
    except httpx.TimeoutException:
        raise LLMError("timeout", "timeout while streaming reasoning")
    except httpx.HTTPError as e:
        raise LLMError("llm_error", f"LM Studio unreachable: {e}")
    return "".join(reasoning), "".join(content) or None, n


LLM_BASE_LIMIT_S = 8.0          # Instant
LLM_LIMIT_PER_TOKEN_S = 0.06    # extra time per reasoning token (the 9B streams ~21 tokens/s)


def time_limit(budget):
    """Hard limit for one LLM stage: 8 s on Instant, plus 60 ms per reasoning token (medium 20 s, high 38 s)."""
    return LLM_BASE_LIMIT_S + LLM_LIMIT_PER_TOKEN_S * (budget if isinstance(budget, int) else 0)


def complete_json(messages, json_schema, thinking, model, timeout=None):
    """One structured completion. `thinking` is a reasoning-token budget (int), a mode name or a bool.
    Budget 0: one call with thinking off. Budget N: stream the reasoning, stop at N tokens, then one
    no-thinking call that includes the notes (unless the model already finished with content).
    Returns dict(content, reasoning, model, ms, thinking_effective, reasoning_tokens, usage)."""
    budget = resolve_thinking(thinking)
    if budget == "adaptive":
        budget = 0                                    # adaptive escalation lives in the agent
    timeout = timeout or time_limit(budget)
    t = time.perf_counter()
    if budget == 0:
        j = _post(_body(messages, json_schema, 1024, model, False), timeout)
        msg = j["choices"][0]["message"]
        return {"content": msg.get("content") or "", "reasoning": "", "model": model,
                "ms": round((time.perf_counter() - t) * 1000), "thinking_effective": False,
                "reasoning_tokens": 0, "usage": j.get("usage", {})}
    notes, content, n = _stream_reasoning(_body(messages, json_schema, 4096, model, True), budget, t + timeout)
    if content is None:
        msgs = [dict(m) for m in messages]
        msgs[-1]["content"] += f"\n\nYour notes so far (may be incomplete): {notes[-2000:]}"
        j = _post(_body(msgs, json_schema, 1024, model, False), max(5.0, timeout - (time.perf_counter() - t)))
        content, usage = j["choices"][0]["message"].get("content") or "", j.get("usage", {})
    else:
        usage = {}
    return {"content": content, "reasoning": notes, "model": model, "ms": round((time.perf_counter() - t) * 1000),
            "thinking_effective": n > 0, "reasoning_tokens": n, "usage": usage}


# ---------- cloud LLM: the OpenAI API, structured output (the only LLM in hosted mode) ----------
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_DEFAULT_MODEL = "gpt-6-luna"
OPENAI_TIMEOUT_S = 25.0
OPENAI_UNAVAILABLE = "The language model is unavailable right now. Please try again."
_openai_http = None     # tests inject an httpx.Client with a fake transport


def openai_model():
    return settings.get("OPENAI_MODEL", OPENAI_DEFAULT_MODEL)


def openai_configured():
    return settings.has("OPENAI_API_KEY")


def complete_json_openai(messages, json_schema, thinking=0, model=None, timeout=OPENAI_TIMEOUT_S):
    """Same contract as complete_json. The model fills the QuerySpec; it never writes SQL. `model` is ignored:
    the server's OPENAI_MODEL decides. Error bodies are logged by status only, never sent to the visitor."""
    global _openai_http
    if not openai_configured():
        raise LLMError("llm_error", "OpenAI is not configured on the server")
    name = openai_model()
    body = {"model": name, "messages": messages, "max_completion_tokens": 4000,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "QuerySpec", "strict": True, "schema": strict_schema(json_schema)}}}
    effort = settings.get("OPENAI_REASONING_EFFORT", "low")
    if effort != "default":
        body["reasoning_effort"] = effort
    limits.spend("openai")
    _openai_http = _openai_http or httpx.Client()
    t = time.perf_counter()
    try:
        r = _openai_http.post(OPENAI_CHAT_URL, json=body, timeout=timeout,
                              headers={"Authorization": f"Bearer {settings.get('OPENAI_API_KEY')}"})
    except httpx.TimeoutException:
        raise LLMError("timeout", OPENAI_UNAVAILABLE)
    except httpx.HTTPError as e:
        log.warning("OpenAI unreachable: %s", type(e).__name__)
        raise LLMError("llm_error", OPENAI_UNAVAILABLE)
    if r.status_code != 200:
        try:
            err = r.json()["error"]
            detail = f"{err.get('code')} {err.get('param')}"
        except Exception:
            detail = "no error body"
        log.warning("OpenAI HTTP %s (%s)", r.status_code, detail)
        raise LLMError("llm_error", OPENAI_UNAVAILABLE)
    j = r.json()
    content = j["choices"][0]["message"].get("content") or ""
    try:
        content = _json.dumps(drop_nulls(_json.loads(content)), ensure_ascii=False)
    except ValueError:
        pass
    usage = j.get("usage") or {}
    return {"content": content, "reasoning": "", "model": name, "ms": round((time.perf_counter() - t) * 1000),
            "thinking_effective": None,
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0), "usage": usage}


# ---------- cloud LLM: the Codex CLI on this machine (`codex exec`, ChatGPT login), structured output ----------
import json as _json  # noqa: E402
import os as _os  # noqa: E402
import subprocess as _subprocess  # noqa: E402
import tempfile as _tempfile  # noqa: E402

CLOUD_MODEL_NAME = "codex-cli"
CLOUD_TIMEOUT_S = 12.0          # then the agent falls back ONCE to the local model


def cloud_model():
    return CLOUD_MODEL_NAME


def cloud_available():
    import shutil
    return shutil.which("codex") is not None


def strict_schema(schema):
    """Strict structured output (what `codex exec --output-schema` accepts) wants every property in `required`
    (optional = nullable), additionalProperties false, anyOf instead of oneOf, enum instead of const,
    and no default/format/title."""
    def walk(n):
        if isinstance(n, list):
            return [walk(x) for x in n]
        if not isinstance(n, dict):
            return n
        out = {}
        for k, v in n.items():
            if k in ("default", "title", "format", "discriminator", "minItems", "maxItems", "minLength",
                     "maxLength", "minimum", "maximum"):
                continue
            out["anyOf" if k == "oneOf" else k] = v if k in ("enum", "required") else walk(v)
        if "const" in out:
            out["enum"] = [out.pop("const")]
        if out.get("type") == "object" and "properties" in out:
            req = set(out.get("required", []))
            for name, sub in out["properties"].items():
                if name not in req:
                    out["properties"][name] = {"anyOf": [sub, {"type": "null"}]}
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out
    return walk(_json.loads(_json.dumps(schema)))


def drop_nulls(o):
    """Undo strict_schema's nullable optionals so Pydantic defaults apply again (person stays: it is required)."""
    if isinstance(o, dict):
        return {k: drop_nulls(v) for k, v in o.items() if v is not None or k == "person"}
    if isinstance(o, list):
        return [drop_nulls(v) for v in o]
    return o


def complete_json_cloud(messages, json_schema, thinking=0, model=None, timeout=CLOUD_TIMEOUT_S):
    """Same contract as complete_json, answered by `codex exec` (no API key: the machine's ChatGPT login).
    Thinking modes apply to local only; the CLI's default effort is used."""
    prompt = "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in messages)
    prompt += "\n\nReply with the QuerySpec JSON only."
    t = time.perf_counter()
    with _tempfile.TemporaryDirectory() as d:
        sp, op = _os.path.join(d, "schema.json"), _os.path.join(d, "out.txt")
        with open(sp, "w") as f:
            _json.dump(strict_schema(json_schema), f)
        cmd = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral",
               "--output-schema", sp, "-o", op, "-"]
        try:
            r = _subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=d)
        except _subprocess.TimeoutExpired:
            raise LLMError("timeout", f"timeout after {timeout:g}s")
        except FileNotFoundError:
            raise LLMError("llm_error", "codex CLI not found")
        if r.returncode != 0 or not _os.path.exists(op):
            raise LLMError("llm_error", f"codex exec failed: {(r.stdout + r.stderr)[-200:]}")
        content = open(op, encoding="utf-8").read().strip()
    try:
        content = _json.dumps(drop_nulls(_json.loads(content)), ensure_ascii=False)
    except ValueError:
        pass
    return {"content": content, "reasoning": "", "model": CLOUD_MODEL_NAME, "ms": round((time.perf_counter() - t) * 1000),
            "thinking_effective": None, "reasoning_tokens": 0, "usage": {}}
