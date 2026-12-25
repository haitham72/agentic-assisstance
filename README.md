# People Assistance

A voice-first, bilingual (**English / Arabic**) financial assistance assistant and case-management app over synthetic charity records (`Cash`, `Office`, `Medical`).

Ask natural questions by voice or text — *"How many grants did Ahmed Al Mansoori get this year?"*, *"Who received the most assistance last month?"*, *"how many divorced women"*, *"كم مبلغ المساعدات الطبية في أبريل ٢٠٢٥؟"* — and receive an exact SQL-grounded answer, a concise spoken summary, an interactive chart, and the underlying request records with attached document photos.

## How It Works
Instead of letting an LLM write SQL, the model fills a strict Pydantic `QuerySpec` (enforced via JSON schema). Deterministic Python resolves names (clarifying ambiguous matches like *"Saeed"*), resolves relative/calendar dates against `as_of`, compiles read-only SQLAlchemy Core queries over SQLite views, and builds charts, evidence cards, follow-up chips, and short spoken summaries.

- **Local or Cloud Model:** Qwen 3.5 (`4B` / `9B` in LM Studio) with `Instant | Medium | High` thinking modes, or **Codex CLI** (`codex-cli`) in Cloud mode.
- **Local or Cloud Audio:** `mlx-whisper` + Kokoro EN / macOS `say` AR locally, or Google Cloud Speech-to-Text + Text-to-Speech in Cloud mode.
- **Verified Accuracy (`qwen/qwen3.5-9b`, Instant):** **51/51** on the golden set (~2.1 s avg, 0 wrong numbers across consecutive sequential runs) and **20/20** on the held-out G3 paraphrase set (~1.8 s avg).

See [SETUP.md](SETUP.md) for the complete install & run guide, [ARCHITECTURE.md](ARCHITECTURE.md) for the full system design, [Plan/API_CONTRACT.md](Plan/API_CONTRACT.md) for the HTTP API, and [CLAUDE.md](CLAUDE.md) for development rules.

## Hosted demo
One Docker image (`Dockerfile`, `render.yaml`) serves the web app and API on one origin, with Postgres (Supabase session pooler) in a dedicated schema, the OpenAI API for the model and Google Cloud for audio. Settings and behaviour: [Plan/API_CONTRACT.md](Plan/API_CONTRACT.md) (Hosted mode). Local use is unchanged.

## Quick Start

**One-shot command** (installs missing deps, builds DB if needed, starts Kokoro, backend `:8765`, and React UI `:5190`):
```bash
./start.sh
```
*(Pass `--install` to force reinstall, `--rebuild-db` to regenerate `data/assistance.db`, or `--check` to run the 6-scenario smoke check.)*

Or run the steps manually:
```bash
# 1. Install dependencies & start local English TTS
uv sync
docker compose -f infra/kokoro.yml up -d

# 2. Generate synthetic dataset (80 people, 1,210 requests, 300 stories, 45 attachments)
uv run python scripts/generate_data.py
uv run python scripts/load_data.py

# 3. Run backend tests
uv run pytest -q

# 4. Start backend API (:8765) and React app (:5190)
uv run uvicorn app.server:app --port 8765
cd app-web && npm install && npm run dev -- --port 5190
```

Open `http://127.0.0.1:5190` in Chrome (desktop or iPhone device mode).

## Repository Layout

| Path | Contents |
|---|---|
| `start.sh` | One-shot install, database build, and launcher (`:8031`, `:8765`, `:5190`) |
| `SETUP.md` | Complete install, `.env`, service startup, and troubleshooting guide |
| `ARCHITECTURE.md` | System architecture, switches, data model, security & verification |
| `CLAUDE.md` | Engineering rules and development commands |
| `Plan/` | Live specs: `API_CONTRACT.md` and `INTAKE_EXTRACTION.md` |
| `app/` | FastAPI server, QuerySpec engine, SQL compiler, voice/TTS, case truth, bench |
| `app-web/` | Mobile-first React + TypeScript + Vite UI |
| `scripts/` | Data generator, DB loader, story merger, oracle builder, benchmark & demo checks |
| `golden/` | 101 questions, hand-written `oracle.sql`, `expected.json`, held-out `holdout.json` |
| `seed/` | 300 authored stories (`long_stories.jsonl`), templates, briefs, document tiles |
| `tests/` | `pytest` suite (`234` tests) |
| `infra/` | Kokoro TTS Docker Compose definition |
