#!/usr/bin/env python3
"""Ask a cloud model to propose how to cover a failed question. Nothing is implemented here.

  propose.py F001 [--dry-run] [--timeout 600] [--via claude|codex] [--model ID]
      reads reports/proposals/F001/packet.md, writes proposal.json + proposal.md next to it

Transports:
  claude (default)  `claude -p` with NO tools (--tools "", no MCP servers, no slash commands/skills, no session saved),
                    run in an empty temp dir. The model can only see the prompt text, so the packet is its entire world.
  codex             `codex exec`. Its read-only sandbox blocks WRITES, not reads: the model can run shell commands that
                    read any path your user can (including data/assistance.db). Use it only if you accept that.
Whatever the transport, the exact prompt string is leak-checked right before it is sent (exit 2 on any hit), so a
hand-edited packet cannot bypass the gate.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import PROPOSALS, leak_check, sensitive_terms  # noqa: E402
import failed_queries as fq  # noqa: E402
from app.llm import strict_schema  # noqa: E402

STR, STRS = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "interpretation": STR,                       # what the user most likely meant
        "should_refuse": {"type": "boolean"},        # true when this cannot be answered correctly from this data
        "refuse_reason": STR,
        "ambiguities": {"type": "array", "items": {"type": "object", "properties": {
            "question": STR, "options": STRS}, "required": ["question", "options"]}},
        "expressible_today": {"type": "boolean"},    # true if the CURRENT QuerySpec already covers it (then the fix is the prompt)
        "current_spec_attempt": STR,
        "new_primitives": {"type": "array", "items": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["metric", "group_by", "filter", "mode", "having", "compare", "other"]},
            "name": STR, "definition": STR, "compiler_sketch": STR, "files_to_change": STRS},
            "required": ["kind", "name", "definition", "compiler_sketch", "files_to_change"]}},
        "other_questions_unlocked": STRS,            # paraphrases / siblings this one change also answers (aim for 4+)
        "test_cases": {"type": "array", "items": {"type": "object", "properties": {
            "question": STR, "oracle_sql": STR, "kind": {"type": "string", "enum": ["value", "rows", "rows_unordered"]}},
            "required": ["question", "oracle_sql", "kind"]}},
        "risks": STRS,
    },
    "required": ["interpretation", "should_refuse", "refuse_reason", "ambiguities", "expressible_today",
                 "current_spec_attempt", "new_primitives", "other_questions_unlocked", "test_cases", "risks"],
}

INSTRUCTIONS = """You are helping extend a small question-answering system over charity assistance records.
A small local LLM fills a QuerySpec (JSON form); a compiler turns that into SQL over the view v_exec_assistance. The LLM never writes SQL.
One question could not be answered (see the packet below). Decide how to cover it:

1. If the current QuerySpec can already express it, say so and show the spec; the fix is then a prompt rule, not new code.
2. Otherwise propose the MOST GENERAL extension: a new metric, group_by value, filter, mode, having option or comparison
   in the existing spec. Never propose a handler for this one question. List 4+ sibling questions the same change also answers.
3. If the question is ambiguous, give the clarifying question(s) with 2-3 concrete options each, written as real alternatives.
4. Give test cases (the question plus oracle_sql, plain SQLite over v_exec_assistance, half-open date ranges, as-of 2026-12-07 23:59:59).
   The oracle SQL is only used to compute the expected answer; a human will check it.
5. If it cannot be answered correctly from this data, set should_refuse true and say why. A refusal is better than a wrong number.
Be concrete about files: app/schema.py (the form), app/metrics.py (metric registry), app/compiler.py (SQL builder), app/prompt.py.
The packet contains sample rows only; do not assume values beyond them. Reply with the JSON object only."""


def render_md(p):
    L = [f"# Proposal\n\n**Interpretation:** {p['interpretation']}\n"]
    if p["should_refuse"]:
        L.append(f"**The model recommends refusing:** {p['refuse_reason']}\n")
    if p["expressible_today"]:
        L.append(f"**Already expressible** with the current spec: `{p['current_spec_attempt']}`. The fix is a prompt rule.\n")
    if p["ambiguities"]:
        L.append("## Clarifying questions")
        for a in p["ambiguities"]:
            L.append(f"- {a['question']}\n" + "\n".join(f"  - ({chr(97 + i)}) {o}" for i, o in enumerate(a["options"])))
    if p["new_primitives"]:
        L.append("\n## New primitives")
        for n in p["new_primitives"]:
            L.append(f"### {n['kind']}: {n['name']}\n{n['definition']}\n\nSketch: {n['compiler_sketch']}\n\nFiles: {', '.join(n['files_to_change'])}")
    L.append("\n## Other questions this unlocks\n" + "\n".join(f"- {q}" for q in p["other_questions_unlocked"]))
    L.append("\n## Test cases (oracle SQL needs human review)")
    for t in p["test_cases"]:
        L.append(f"- **{t['question']}** ({t['kind']})\n  ```sql\n  {t['oracle_sql'].strip()}\n  ```")
    L.append("\n## Risks\n" + "\n".join(f"- {r}" for r in p["risks"]))
    return "\n".join(L) + "\n"


def run_claude(prompt, timeout, model):
    """Tool-less: no built-in tools, no MCP servers, no skills; empty cwd; nothing persisted."""
    cmd = ["claude", "-p", "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
           "--output-format", "json", "--json-schema", json.dumps(PROPOSAL_SCHEMA)]
    if model:
        cmd += ["--model", model]
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                           cwd=tmp, shell=(os.name == "nt"))
    try:
        out = json.loads(r.stdout)
    except ValueError:
        sys.exit(f"claude returned no JSON: {(r.stdout + r.stderr)[-400:]}")
    if out.get("is_error") or not out.get("structured_output"):
        sys.exit(f"claude failed: {str(out.get('result') or out)[:400]}")
    return out["structured_output"]


def run_codex(prompt, timeout, model):
    print("WARNING: codex can read local files (its sandbox only blocks writes). Prefer --via claude.", file=sys.stderr)
    with tempfile.TemporaryDirectory() as tmp:
        sp, op = os.path.join(tmp, "schema.json"), os.path.join(tmp, "out.json")
        Path(sp).write_text(json.dumps(strict_schema(PROPOSAL_SCHEMA)), encoding="utf-8")
        cmd = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral",
               "--output-schema", sp, "-o", op, "-"]
        if model:
            cmd[2:2] = ["-m", model]
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                           cwd=tmp, shell=(os.name == "nt"))
        if r.returncode != 0 or not os.path.exists(op):
            sys.exit(f"codex failed: {(r.stdout + r.stderr)[-400:]}")
        return json.loads(Path(op).read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--via", choices=("claude", "codex"), default="claude")
    ap.add_argument("--model", default=os.environ.get("COMPOSABLE_SQL_CLOUD_MODEL"),
                    help="model id for the chosen CLI; default is that CLI's own default")
    args = ap.parse_args()
    d = PROPOSALS / args.id
    packet = (d / "packet.md").read_text(encoding="utf-8")        # missing file = packet step not done yet
    prompt = INSTRUCTIONS + "\n\n" + packet
    leaks = leak_check(prompt, sensitive_terms())                 # re-check the exact string, not the file from earlier
    if leaks:
        print(f"LEAK CHECK FAILED on the prompt, nothing sent. Still present: {leaks}", file=sys.stderr)
        sys.exit(2)
    if args.dry_run:
        print(prompt)
        return
    try:
        proposal = (run_claude if args.via == "claude" else run_codex)(prompt, args.timeout, args.model)
    except FileNotFoundError:
        sys.exit(f"{args.via} CLI not found: use the fallback in SKILL.md (propose from the packet yourself).")
    except subprocess.TimeoutExpired:
        sys.exit(f"{args.via} timed out after {args.timeout}s")
    (d / "proposal.json").write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    (d / "proposal.md").write_text(render_md(proposal), encoding="utf-8")
    fq.set_state(args.id, "proposed")
    print(f"proposal written: {d / 'proposal.md'}")


if __name__ == "__main__":
    main()
