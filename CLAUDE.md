# People Assistance — Agent Instructions

A bilingual (English / Arabic) voice-first assistant and case-management app over synthetic charity financial assistance records (`cash`, `office`, `medical`).

**Sources of truth:**
- System architecture & invariants: [ARCHITECTURE.md](ARCHITECTURE.md)
- Backend ⇄ Frontend API contract: [Plan/API_CONTRACT.md](Plan/API_CONTRACT.md)
- Phase 2b intake extraction & case truth spec: [Plan/INTAKE_EXTRACTION.md](Plan/INTAKE_EXTRACTION.md)
- Metric & date definitions: `app/metrics.py`, `app/dates.py`, `scripts/load_data.py`

## Hard Rules
- **Never write SQL, dates, IDs, or math in the LLM.** Every SQL query comes from `app/compiler.py` via SQLAlchemy Core with allowlisted columns and bound parameters.
- **Single definitions:** Metrics live only in `app/metrics.py`; periods live only in `app/dates.py`.
- **SQL cap:** At most 2 data SQL calls per question (person lookup + query, or 1 repair), enforced in `app/agent.py`.
- **Time & money:** Time uses configured `as_of` (`2026-12-07 23:59:59` Dubai for tests), stored as local `YYYY-MM-DD HH:MM:SS` with half-open `[start, end)` ranges. Never use SQLite `'now'`. Store money as whole AED `INTEGER`s.
- **Model Cloud = Codex CLI** (`codex exec --output-schema`, `12 s` timeout, 1 fallback to local). **Never use the OpenAI API for the LLM** locally. Exception: hosted mode (`HOSTED=1`) uses the OpenAI API for the model and Google for audio, and nothing else (Plan/API_CONTRACT.md, Hosted mode).
- **Audio Cloud = Google Cloud STT v1 & TTS v1**, plus OpenAI transcription (`gpt-4o-mini-transcribe`) as a user-selectable cloud **STT-only** provider (`stt_provider`). Never loop live Google/OpenAI API calls in tests (1 EN + 1 AR live check max; use fake transports in pytest).
- **Audio playback:** **Never use browser `window.speechSynthesis`.** Only auto-speak voice-initiated questions, using `answer.spoken_summary`.
- **Sequential benchmarks only:** Never run overlapping LM Studio benchmark runs; gate passes require two consecutive identical sequential runs with 0 wrong numbers.
- Never touch HAV containers or ports `8000`, `8001`, `5173`, `5180`, `5433`, `5434`, `8010`, `8021`.
- **Synthetic data only.** Gender, nationality, religion, and language are never inputs to severity or pre-check scoring.
- **Failure fix ladder:** First a general prompt rule/example in `app/prompt.py` (`prompt_tokens() <= 3500`), then generalize an existing primitive, then a new primitive. Never write question-specific handlers. Log changes in `reports/LOG.md`.

## Layout & Ports
- `app/` — FastAPI server (`:8765`), `agent.py`, `schema.py`, `compiler.py`, `metrics.py`, `dates.py`, `people.py`, `llm.py`, `prompt.py`, `blocks.py`, `suggestions.py`, `voice.py`, `tts.py`, `screens.py`, `case_truth.py`, `bench.py`, `compare.py`, `settings.py`
- `app-web/` — React + Vite mobile-first UI (`:5190`)
- `infra/kokoro.yml` — Local English Kokoro TTS container (`pa-kokoro-tts` on `127.0.0.1:8031`)
- `scripts/` — `generate_data.py`, `load_data.py`, `build_expected.py`, `enrich_cases.py`, `merge_stories.py`, `run_matrix.py`, `demo_check.py`
- `golden/` — `questions.json`, `oracle.sql`, `expected.json`, `holdout.json` (never tune against holdout)
- `seed/` — `stories.jsonl`, `story_briefs.jsonl`, `long_stories.jsonl`, `attachments/`

## Commands
```bash
uv sync                                                      # install Python deps
docker compose -f infra/kokoro.yml up -d                     # start local English Kokoro TTS (:8031)
uv run python scripts/merge_stories.py                       # merge DeepSeek story batches -> seed/long_stories.jsonl
uv run python scripts/generate_data.py                       # write data/*.csv (seed 42)
uv run python scripts/load_data.py                           # rebuild data/assistance.db
uv run python scripts/build_expected.py                      # oracle.sql -> golden/expected.json
uv run pytest -q                                             # full backend test suite
uv run uvicorn app.server:app --port 8765                    # backend API (:8765)
cd app-web && npm install && npm run dev -- --port 5190      # React UI (:5190)
cd app-web && npm run build                                  # frontend production build check
uv run python -m app.agent "question" --model qwen/qwen3.5-9b [--thinking instant|medium|high]
uv run python scripts/run_matrix.py all 42 0                 # sequential Instant matrix
uv run python scripts/run_matrix.py --holdout all 42 0       # G3 holdout evaluation
uv run python scripts/demo_check.py --model qwen/qwen3.5-9b  # live server health + 6 demo scenarios
```
