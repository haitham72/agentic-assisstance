# People Assistance — Agent Instructions

A bilingual (English / Arabic) voice-first assistant and case-management app over synthetic charity financial assistance records (`cash`, `office`, `medical`).

**Sources of truth:**
- System architecture & invariants: [ARCHITECTURE.md](ARCHITECTURE.md)
- Backend ⇄ Frontend API contract: [Plan/API_CONTRACT.md](Plan/API_CONTRACT.md)
- Phase 2b intake extraction & case truth spec: [Plan/INTAKE_EXTRACTION.md](Plan/INTAKE_EXTRACTION.md)
- Metric & date definitions: `app/metrics.py`, `app/dates.py`, `scripts/load_data.py`

## Skills & experiments
- `composable-sql` (`.claude/skills/composable-sql/`): when a question is unsupported or answered wrongly, log it, send a sanitized packet to a cloud model for a proposal, get the owner's approval, implement on branch `enhance/composable-sql`, test on LM Studio against a baseline.
- `experiment/REPORT.md`: compiler vs LangChain SQL toolkit results. Decision: keep the compiled QuerySpec, grow its form generally; do not add one-off handlers.
- The old "Hard Rules" section was removed on the owner's instruction (LLM-generated, not owner-stated); do not re-add it without asking.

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
