"""FastAPI server (port 8765). Endpoints follow Plan/API_CONTRACT.md."""
from pathlib import Path
from typing import Literal, Optional, Union

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel

from app import agent, bench, gate, limits, llm, screens, settings, tts, voice

ROOT = Path(__file__).resolve().parent.parent
WEB_DIST = ROOT / "app-web" / "dist"
HOSTED_DOCS = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.hosted() else {}
app = FastAPI(title="People Assistance", **HOSTED_DOCS)
PAID_PATHS = ("/api/ask", "/api/voice", "/api/tts")
DEV_PATHS = ("/api/bench", "/api/reports", "/api/questions")       # developer tools: off on a public link
MAX_JSON_BYTES = 16 * 1024


def _visitor(request):
    """The proxy in front of the app (Render) puts the caller's address in these headers."""
    h = request.headers
    return (h.get("cf-connecting-ip") or h.get("true-client-ip") or h.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else "unknown"))


def _refuse(status, message):
    return JSONResponse(status_code=status, content={"status": "error", "message": message})


def _headers(response):
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.middleware("http")
async def public_guard(request: Request, call_next):
    gated = bool(settings.get("ACCESS_CODE"))
    if not settings.hosted() and not gated:
        return await call_next(request)
    stopped = gate.check(request, _visitor(request))
    if stopped is not None:
        return _headers(stopped)
    if not settings.hosted():
        return _headers(await call_next(request))
    path = request.url.path
    if path.startswith(DEV_PATHS):
        return _refuse(403, "Developer tools are turned off on this demo.")
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            return _refuse(411, "The request size is missing.")
        most = voice.HOSTED_MAX_BYTES + 4096 if path == "/api/voice" else MAX_JSON_BYTES
        if int(size) > most:
            return _refuse(413, "That recording is too long. Please record a shorter question." if path == "/api/voice"
                           else "That request is too large.")
        if path in PAID_PATHS and not limits.allow(_visitor(request)):
            return _refuse(429, limits.RATE_MESSAGE)
    return _headers(await call_next(request))


@app.exception_handler(limits.LimitReached)
def limit_reached(request: Request, exc: limits.LimitReached):
    return _refuse(429, str(exc))


for _name in ("assets", "demo"):
    if (WEB_DIST / _name).is_dir():
        app.mount(f"/{_name}", StaticFiles(directory=WEB_DIST / _name), name=_name)
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5190", "http://localhost:5190"],
                   allow_methods=["*"], allow_headers=["*"])
ATTACHMENTS_DIR = ROOT / "seed" / "attachments"
if ATTACHMENTS_DIR.is_dir():
    app.mount("/files", StaticFiles(directory=ATTACHMENTS_DIR), name="files")


class AskBody(BaseModel):
    session_id: str
    question: str
    thinking: Union[str, bool] = "instant"     # instant | medium | high (old page: false/true)
    thinking_budget: Optional[Union[int, str]] = None   # integer 0..1000 or "adaptive" (bench/experiments)
    model: Optional[str] = None            # required for provider local (an LM Studio model name)
    llm: str = "local"                     # local (Qwen in LM Studio) | cloud (Codex CLI, falls back to local)


class ChooseBody(BaseModel):
    session_id: str
    person_reference: str


class ResetBody(BaseModel):
    session_id: str


class BenchBody(BaseModel):
    count: Optional[int] = None
    seed: int = 42
    models: Optional[list[str]] = None
    thinking: list[Union[str, bool]] = ["instant"]                 # modes (or old booleans)
    thinking_budgets: Optional[list[Union[int, str]]] = None       # experiments: ints or "adaptive"
    parallel_models: bool = False


@app.get("/", response_class=HTMLResponse)
def index():
    if settings.hosted() and (WEB_DIST / "index.html").is_file():
        html = (WEB_DIST / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("<head>", "<head><script>window.__HOSTED__=true</script>", 1),
                            headers={"Cache-Control": "no-cache"})
    page = ROOT / "web" / "index.html"
    if page.exists():
        return HTMLResponse(page.read_text(encoding="utf-8"))
    return HTMLResponse("<p>People Assistance API is running. web/index.html has not been built yet.</p>")


@app.get("/api/model")
def model():
    if settings.hosted():
        return {"lm_studio_ok": False, "active": None, "loaded": [], "cloud_model": llm.openai_model(),
                "cloud_ok": llm.openai_configured()}
    loaded, ok = llm.loaded_models()
    return {"lm_studio_ok": ok, "active": loaded[0] if loaded else None, "loaded": loaded,
            "cloud_model": llm.cloud_model(), "cloud_ok": llm.cloud_available()}


@app.post("/api/ask")
def ask(body: AskBody):
    if settings.hosted():                  # the visitor's model and thinking choices do not apply
        if len(body.question) > 500 or len(body.session_id) > 64:
            raise HTTPException(413, "Please ask a shorter question.")
        return agent.ask(body.session_id, body.question, llm_choice="openai")
    if body.llm not in ("local", "cloud"):
        raise HTTPException(422, "llm must be local or cloud")
    try:
        budget = llm.resolve_thinking(body.thinking_budget if body.thinking_budget is not None else body.thinking)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return agent.ask(body.session_id, body.question, budget, body.model, llm_choice=body.llm)


@app.post("/api/choose")
def choose(body: ChooseBody):
    return agent.choose(body.session_id, body.person_reference)


@app.post("/api/reset")
def reset(body: ResetBody):
    agent.reset(body.session_id)
    return {"ok": True}


@app.get("/api/questions")
def questions():
    exp = bench.load_expected()
    qs = bench.load_questions()
    return {"total": len(qs), "with_expected": sum(1 for q in qs if q["id"] in exp),
            "questions": [{"id": q["id"], "question": q["question"], "has_expected": q["id"] in exp,
                           "follow_up_of": q["follow_up_of"]} for q in qs]}


@app.post("/api/bench")
def start_bench(body: BenchBody):
    if body.count is not None and body.count < 1:
        raise HTTPException(400, "count must be a positive number or null")
    raw = body.thinking_budgets if body.thinking_budgets is not None else body.thinking
    if not raw:
        raise HTTPException(400, "thinking must list at least one setting")
    try:
        budgets = [llm.resolve_thinking(x) for x in raw]
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"run_id": bench.start(body.count, body.seed, body.models, budgets, parallel_models=body.parallel_models)}


@app.get("/api/bench/{run_id}")
def bench_status(run_id: str):
    out = bench.public(run_id)
    if out is None:
        raise HTTPException(404, "unknown run_id")
    return out


@app.get("/api/reports")
def reports():
    return bench.list_reports()


@app.get("/api/reports/{name}")
def report(name: str):
    if "/" in name or ".." in name or not name.endswith(".md"):
        raise HTTPException(400, "bad report name")
    p = bench.REPORTS / name
    if not p.exists():
        raise HTTPException(404, "no such report")
    return PlainTextResponse(p.read_text(encoding="utf-8"), media_type="text/markdown")


# ---------- app endpoints (deterministic screen data, no LLM) ----------
def _role(role):
    if role not in ("staff", "approver"):
        raise HTTPException(422, "role must be staff or approver")
    return role


@app.get("/api/home")
def home(role: str = "staff"):
    return screens.home(_role(role))


@app.get("/api/requests")
def requests(status: Optional[str] = None, category: Optional[str] = None, q: Optional[str] = None,
             limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), role: str = "staff"):
    if status and status not in screens.STATUSES:
        raise HTTPException(422, f"status must be one of {screens.STATUSES}")
    if category and category not in screens.CATEGORY_LABELS:
        raise HTTPException(422, "category must be cash, office or medical")
    return screens.list_requests(status, category, q, limit, offset, _role(role))


@app.get("/api/requests/{request_id}")
def request_detail(request_id: str, role: str = "staff"):
    out = screens.request_detail(request_id, _role(role))
    if out is None:
        raise HTTPException(404, "no such request")
    return out


@app.get("/api/people")
def people_list(q: Optional[str] = None):
    return screens.search_people(q)


@app.get("/api/people/{person_reference}")
def person(person_reference: str, range: str = "all", role: str = "staff"):
    if range not in screens.RANGES:
        raise HTTPException(422, "range must be all, 7d, 30d or 90d")
    out = screens.person_profile(person_reference, range, _role(role))
    if out is None:
        raise HTTPException(404, "no such person")
    return out


WARM = {"models": {}, "done": False}   # model id -> seconds of its warm-up call


def _warm_everything():
    """Whisper once, then one tiny LLM call per loaded LM Studio model, so the first question is not cold."""
    import time
    from app import people
    _safe(people.directory)      # name spelling list: read once here, never inside a question's SQL budget
    if settings.hosted():
        WARM["done"] = True
        return
    _safe(voice.warm_up)
    loaded, _ = llm.loaded_models()
    for m in loaded:
        t = time.perf_counter()
        try:
            llm.complete_json([{"role": "user", "content": "Reply with {}"}], {"type": "object"}, 0, m, timeout=60)
            WARM["models"][m] = round(time.perf_counter() - t, 2)
        except Exception:
            WARM["models"][m] = None
    WARM["loaded"] = loaded
    WARM["done"] = True


@app.on_event("startup")
def _startup():
    import threading
    threading.Thread(target=_warm_everything, daemon=True).start()


def _safe(fn):
    try:
        fn()
    except Exception:
        pass            # the first /api/voice call will report the real error


@app.get("/api/health")
def health():
    if settings.hosted():
        ok, google = llm.openai_configured(), bool(settings.has("GOOGLE_STT_API_KEY"))
        return {"ok": ok, "hosted": True, "llm_local_loaded": [], "llm_cloud": {"model": llm.openai_model(), "ok": ok},
                "stt": {"cloud": google}, "tts": {"cloud": tts.cloud_configured()}, "warm": WARM["done"]}
    loaded = WARM.get("loaded")
    if loaded is None:
        loaded, _ = llm.loaded_models()
    cloud = llm.cloud_available()
    return {"ok": bool(loaded) or cloud, "llm_local_loaded": loaded,
            "llm_cloud": {"model": llm.cloud_model(), "ok": cloud},
            "stt": {"local": voice.is_ready(), "cloud": voice.cloud_stt_configured(),
                    "openai": voice.openai_stt_configured()},
            "tts": {"local": tts.local_ready(), "cloud": tts.cloud_configured()},
            "warm": bool(WARM["done"] and voice.is_ready() and all(v is not None for v in WARM["models"].values()))}


class TtsBody(BaseModel):
    text: str
    lang: str = "en"
    audio_mode: str = "local"


@app.post("/api/tts")
def tts_endpoint(body: TtsBody):
    audio = tts.synthesize(body.text, body.lang, body.audio_mode)
    if audio is None:
        return Response(status_code=204)
    engine = "google" if body.audio_mode == "cloud" or settings.hosted() else ("kokoro" if body.lang == "en" else "say")
    return Response(content=audio, media_type="audio/mpeg", headers={"X-TTS-Engine": engine})


@app.post("/api/voice")
async def voice_endpoint(audio: UploadFile = File(...), audio_mode: str = Form("local"),
                         lang: Literal["en", "ar", "auto"] = Form("auto"),
                         stt_provider: Literal["google", "openai"] = Form("google")):
    import os
    data = await audio.read()
    try:
        return await run_in_threadpool(voice.transcribe_bytes, data, os.path.splitext(audio.filename or "")[1],
                                       audio_mode, lang=lang, provider=stt_provider)
    except voice.VoiceError as e:
        return JSONResponse(status_code=504 if e.timeout else 422,
                            content={"status": "error", "stage": "stt", "message": str(e)})
