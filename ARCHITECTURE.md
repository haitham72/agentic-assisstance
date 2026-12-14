# People Assistance — Architecture

A voice-first, bilingual (English / Arabic) assistant and case-management web app over synthetic financial assistance records (Cash, Office, Medical). Built on a **typed composable query** engine where the LLM fills a strict Pydantic `QuerySpec` and deterministic Python handles all person lookup, date resolution, SQL compilation, formatting, evidence, and charting.

---

## 1. End-to-End Request Flow

```
Voice (mic) ──► POST /api/voice (STT: local mlx-whisper OR cloud Google STT v1 / OpenAI transcription, user-selected) ──► transcript text
                                                                                         │
Question ─────► POST /api/ask ──► LLM fills strict QuerySpec JSON (1 call + <=1 repair)  │
                                       │                                                 │
                                       ▼                                                 │
                             Pydantic validation (app/schema.py)                         │
                                       │                                                 │
                                       ▼                                                 │
                     Python resolves person (app/people.py; clarify if ambiguous)        │
                     Python resolves DateRange (app/dates.py, frozen/configured as_of)  │
                                       │                                                 │
                                       ▼                                                 │
                     SQLAlchemy Core builds read-only SQL (app/compiler.py)              │
                     over SQLite views v_exec_assistance & v_exec_people                 │
                                       │                                                 │
                                       ▼                                                 │
                     Deterministic Python outputs:                                       │
                       • answer text + concise spoken_summary (app/agent.py)             │
                       • evidence records + attachments (compiler.run_evidence)          │
                       • visual block: kpi|bar|donut|line|timeline|table (app/blocks.py) │
                       • 2–3 answerable follow-up chips (app/suggestions.py)             │
                                                                                         │
Voice reply ──► POST /api/tts (spoken_summary -> local Kokoro/say OR cloud Google TTS) ◄─┘
```

### Core Invariants
1. **The LLM never writes SQL, calculates dates, resolves IDs, or computes arithmetic.** Every SQL query is compiled in `app/compiler.py` via SQLAlchemy Core with allowlisted columns and bound parameters.
2. **Single source of truth for definitions:**
   - Metrics (`23` metrics, including `paid_count`, `paid_aed`, `net_paid_aed`, `distinct_recipients`, `distinct_people`, `avg_gap_days`, `approval_rate_pct`, `first_paid_date`, `last_paid_date`): `app/metrics.py`.
   - Date ranges & comparison windows: `app/dates.py` (uses configured `as_of`, `2026-12-07 23:59:59` Dubai time in tests; half-open `[start, end)` intervals; never SQLite `'now'`).
3. **Strict query cap:** At most `2` data SQL calls per question (person lookup + query, or 1 repair), enforced by `agent._Run` **per question**: an `adaptive` retry continues the same budget (`_Run(thinking, sql_used)`), so the reported `sql_calls` is the true total. Evidence (`compiler.run_evidence`) runs separately outside the cap; the name spelling list (`people.directory()`) is loaded at server startup, not inside a question.
4. **Honest escape & interpretation check:** When a question cannot be expressed in `QuerySpec`, the model emits `mode: "unsupported"` rather than guessing. Every answer returns `steps` (`person`, `query_spec`, `resolved_period`, `sql`, `rows`) so the UI shows an **Interpreted as** caption for transparency.

---

## 2. Local & Cloud Switches

Both switches live in the React Settings screen and default to `local` (stored in `localStorage`):

| Switch | `local` | `cloud` | Failure / Limit Behavior |
|---|---|---|---|
| **Model (`llm`)** | Qwen 3.5 (`qwen3.5-4b` or `qwen/qwen3.5-9b`) in LM Studio (`127.0.0.1:1234/v1`, `seed: 42`, `temperature: 0`, `response_format: json_schema`) | **Codex CLI** (`codex exec --output-schema`, using local ChatGPT CLI login — **never the OpenAI API for the LLM**) | Cloud has a `12 s` timeout and falls back **once** to `local` (`"fallback": "local"`). Local Instant limit is `8 s` (`+60 ms` per reasoning token). |
| **Audio (`audio_mode`)** | **STT:** `mlx-whisper` (`large-v3-turbo`, domain `initial_prompt`)<br>**TTS:** Kokoro container (`pa-kokoro-tts` on `127.0.0.1:8031`) for EN; macOS `say -v Majed` + `ffmpeg` for AR | **STT:** Google Cloud Speech-to-Text v1 (`en-US` / `ar-AE`, language-scoped `speechContexts`)<br>**TTS:** Google Cloud Text-to-Speech v1 (`GOOGLE_TTS_VOICE_EN/AR`) | Cloud STT (`5 s` limit) falls back to local `mlx-whisper`. TTS (`2 s` limit) returns HTTP `204` on error/timeout and stays silent (**browser `speechSynthesis` is permanently banned**). |

### Thinking Modes (Local Only)
- Defined in `app/llm.py` (`THINKING_BUDGETS`): `instant` (`0`), `medium` (`200`), `high` (`500`), plus internal `adaptive` for benchmarks (no-thinking first; retries with `medium` only if flagged and SQL budget remains, else keeps the first answer).
- `medium` / `high` stream reasoning up to the token budget, abort, and make one no-thinking structured completion carrying those notes.
- Voice answers only auto-speak when the question came from the mic (and Settings **"Auto-read voice answers"** is on), speaking only `spoken_summary` (one short sentence, `<= 20` words).

---

## 3. Data Model & Phase 2b Foundation

Database: `data/assistance.db` (SQLite, git-ignored, deterministically rebuilt by `scripts/generate_data.py` + `scripts/load_data.py`):
- **Core tables:** `people` (80 beneficiaries with gender, nationality, masked Emirates ID), `purchases` (1,210 requests across `cash`, `office`, `medical`; statuses `pending`, `on_hold`, `approved`, `paid`, `rejected`, `cancelled`), `refunds` (52), `budgets`, `attachments` (45 document/photo tiles across 13 cases in `seed/attachments/`).
- **Read-only query views:** `v_exec_assistance` and `v_exec_people`.
- **Case truth & stories (Phase 2b):** `person_profiles`, `case_truth` (structured `CaseProfile` v1, deterministic `severity` 1–5, `missing_info`), `request_tags` (34 controlled tags such as `burn`, `fracture`, `car_accident`, `divorced`, `widowed`, `eviction`), and 300 authored EN/AR stories in `seed/long_stories.jsonl` (falling back to `seed/stories.jsonl` templates for remaining requests).
- **Ethics invariant:** `gender`, `nationality`, `religion`, and `language` are stored for filtering and fairness auditing only — they are **never** inputs to severity or pre-check scoring.

---

## 4. Components & Ports

| Component | Path | Port / URL | Purpose |
|---|---|---|---|
| **Backend API** | `app/server.py` | `http://127.0.0.1:8765` | FastAPI endpoints for QA, voice STT/TTS, health, screens, benchmarks, `/files` static media |
| **React App** | `app-web/` | `http://127.0.0.1:5190` | Mobile-first UI (Home, Requests, Detail, People, Profile, Assistant, Settings) built against `Plan/API_CONTRACT.md` |
| **Kokoro TTS** | `infra/kokoro.yml` | `http://127.0.0.1:8031` | Local English neural TTS container (`pa-kokoro-tts`) |
| **LM Studio** | External | `http://127.0.0.1:1234` | Local Qwen inference server |
| **Dev Tester** | `web/index.html` | `http://127.0.0.1:8765/` | Legacy static tester page |

---

## 5. Security & Verification

- **Secrets:** `.env` and `.env.hav` are git-ignored via `.env*`. Keys are read only via `app/settings.py` (`.env.hav` if present, else `.env`) and never printed or logged.
- **Golden verification (`golden/`):**
  - `questions.json` (109 questions), hand-written `oracle.sql` (base tables only) → `expected.json` (59 scored questions), plus held-out `holdout.json` (20 paraphrased questions for G3).
  - **Measured benchmarks (`qwen/qwen3.5-9b`, Instant, sequential):** **51/51** on the original 51 scored questions (0 wrong numbers, ~2.09 s avg across two consecutive identical runs) and **20/20** on G3 holdout (0 wrong numbers, 1.77 s avg); `demo_check.py` **6/6 PASS**.
  - **Tests:** `uv run pytest -q` (300+ tests using isolated temp DBs and fake transports for LLM/STT/TTS).

## 6. Closing coverage gaps (composable-sql skill)

The compiled path answers only what `QuerySpec` can express, so gaps are closed by growing the form generally. Loop: log the failed question (`reports/failed_queries.jsonl`, local) -> sanitized packet (identifying values replaced, 3 random sample rows per table from an allowlist, hard leak check on the exact text sent) -> tool-less cloud proposal (new metric / grouping / filter / comparison, clarification options, oracle SQL) -> owner approval -> implement on `enhance/composable-sql` -> baseline-vs-after LM Studio run. A change passes only if new cases pass, golden passes do not drop, wrong numbers do not rise and pytest is green. Expected answers come from oracle SQL over base tables, never from the new code. See `.claude/skills/composable-sql/SKILL.md` and `experiment/REPORT.md`.
