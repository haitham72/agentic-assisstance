# People Assistance — agent instructions

A local question-answering assistant over fictional records of financial assistance. People request money (cash, medical or work). Each request is approved or rejected, then paid, and part of it is sometimes refunded later. Users ask in English or Arabic, for example "how much did P001 get this year?". If a name matches several people, the app asks "which one?".

**Source of truth:** [Plan/START_HERE.md](Plan/START_HERE.md). Read it before you change anything. The API between the backend and the page is [Plan/API_CONTRACT.md](Plan/API_CONTRACT.md). Schema and definitions live in `scripts/load_data.py`, `app/metrics.py` and `app/dates.py`; the golden questions (with intents) are in `golden/questions.json`. Fixture facts (P001–P006) live in `scripts/generate_data.py` and `tests/`.

## Architecture
question → local LLM produces a `QuerySpec` (Pydantic JSON, schema-enforced) → validator → find the person in Python (clarify if ambiguous) → resolve dates in Python → SQLAlchemy Core builds the SQL → SQLite views (read-only) → rows → short grounded answer.

## Hard rules
- The LLM never writes SQL and never calculates dates or IDs. Every SQL statement comes from `app/compiler.py`, via SQLAlchemy Core, with allowlisted columns and every value bound as a parameter.
- Metric definitions live only in `app/metrics.py`. Period definitions live only in `app/dates.py`.
- At most 2 data queries per question (a person lookup plus the query, or one repair), enforced in code.
- Time comes from the configured `as_of` (frozen at `2026-12-07 23:59:59` Dubai for tests). Never use SQLite's `'now'`. Store times as Dubai local `YYYY-MM-DD HH:MM:SS` with no offset, and use half-open `[start, end)` ranges.
- Store money as whole AED in INTEGER columns.
- Every number in an answer must come from the result rows.
- Expected test answers come from independent oracle SQL over the base tables. Never take them from the agent's own output.
- When a question fails: first a prompt example, then make an existing primitive more general, and only then a new primitive. Never write a handler for one specific question. Log each change in `reports/LOG.md`.
- Synthetic data only. Never judge eligibility, misuse or intent. Never read or print `.env*`.

## Local environment
- Database: `data/assistance.db` (SQLite, git-ignored, rebuilt by the scripts).
- Server: `app/server.py` on port **8765**. Don't use ports 8000, 8001, 5173, 5180, 8010 or 8021, and don't touch the HAV project or its Docker containers.
- LLM: LM Studio at `http://127.0.0.1:1234/v1`, using whichever model is loaded, with `response_format: json_schema`.

## Scope
One static page (`web/index.html`, vanilla JS, no build) plus the API. No LangGraph, RAG, write tools or multi-agent setups. `design/*.jpg` are domain context only.

## Commands
```
uv sync                                    # install deps
uv run python scripts/generate_data.py     # write data/*.csv (deterministic, seed 42)
uv run python scripts/load_data.py         # rebuild data/assistance.db from the CSVs
uv run python scripts/build_expected.py    # run golden/oracle.sql over the base tables -> golden/expected.json
uv run pytest -q                           # tests build their own data in a temp dir
uv run uvicorn app.server:app --port 8765  # API + web/index.html on http://127.0.0.1:8765
uv run python -m app.agent "question" --model qwen3.5-4b [--think]   # ask one question from the CLI
```
uv run python scripts/demo_check.py --model qwen3.5-4b   # pre-demo check against a running server: health + 6 scenarios
uv run python scripts/run_matrix.py all 42 0,200,500,adaptive   # bench matrix (sequential; never run two at once)
Both scripts take optional paths: `generate_data.py [out_dir]`, `load_data.py [data_dir] [db_path]`.
