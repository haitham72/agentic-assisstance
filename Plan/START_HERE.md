# People Assistance — Start Here (the plan to execute)

**What it is:** a Sheikh's office gives money to people in need. Every request falls into one of three categories (cash, medical or work/office). It gets approved or rejected, then paid, and part of it is sometimes refunded later. You ask questions in English or Arabic and get exact answers from the database.

**End goal (later phase):** someone picks up a phone and asks "How many grants did Waseem get this year?" If there are 4 people called Waseem, the app replies "Which Waseem?" and shows them. The user taps one and gets the answer. If there's only one Waseem, it just answers.

**This phase:** a fast **test loop**. Ask a question, look at the result, and check it against the correct answer. Then run 10, 20, 30 or all of the golden questions against whichever model is loaded in LM Studio, read the report, fix what broke, and run again. The point is to find out how few primitives and functions it takes to make answers **general** (they handle new wordings) and **deterministic** (the same question always gives the same answer).

## How it works
```
question → local LLM fills in a QuerySpec (JSON form, Pydantic, schema-enforced)
        → Python: validate → find the person (ask "which one?" if needed) → work out the dates
        → SQLAlchemy builds the SQL → SQLite (read-only views) → rows → short answer
```
The LLM **never writes SQL**. The database, the date math, finding the person and the SQL are all ordinary, tested Python.

## Docs
| File | Role |
|---|---|
| `START_HERE.md` | **The plan.** If anything conflicts, this file wins. |
| `API_CONTRACT.md` | The JSON API between the backend and the one-page tester (`web/index.html`) |
| `DESIGN.md` | Reference: what the app screens show, plus design vs data mismatches. Later phase. |

## Decisions
1. **SQLite + SQLAlchemy Core.** The database is one file, `data/assistance.db`, with no server and no Docker. All SQL is built with SQLAlchemy Core, so moving to Postgres later is mostly a change of connection URL.
   - **Times:** store them as **Dubai local time** text, `YYYY-MM-DD HH:MM:SS`, with no offset. *(SQLite's `date()` converts strings that carry an offset to UTC, which shifts dates near midnight.)* The views expose `*_date` columns as `YYYY-MM-DD`.
   - **Money:** store whole AED as INTEGER. Every amount in the dataset is a whole number.
   - **Read-only:** the app opens the database as `file:...?mode=ro` and sets `PRAGMA query_only=ON`. The compiler only lets queries touch the two views.
2. **The LLM runs locally.** LM Studio at `http://127.0.0.1:1234/v1`. The model is whichever one is loaded; the app reads it from `/v1/models` and records it. Use `response_format: json_schema` so the output must match the schema. The thinking setting is configurable and recorded in each report.
3. **Use named metrics** from `app/metrics.py`, the single source for every definition. Example: `paid_aed` = sum of `paid_amount` over paid rows, dated by `paid_date`. Each metric carries its own filter and date column.
4. **Periods are one general type, not a growing list.** Use a `DateRange` discriminated union:
   - `preset`: today, yesterday, this_month, last_month, this_year, last_year, all_time
   - `relative`: N days, weeks, months or years, `rolling` or `completed`
   - `calendar_month`: a month, with or without a year. Without one, it means the most recent occurrence already finished, so "last June" works.
   - `calendar_year`
   - `absolute`: start date and exclusive end date

   Python turns a `DateRange` into dates relative to `as_of`. The model never calculates dates. The answer always states the dates it actually used.
5. **Finding a person is Python's job, not the model's.** The model only writes down what the user said: `person: {"name": "Waseem"}` or `{"reference": "P005"}`. Python then looks the name up (case-insensitive; any part of the English or Arabic name; this counts as SQL call 1):
   - 0 matches: say so.
   - 1 match: carry on.
   - 2 or more: return `status: "clarify"` with the candidates, and keep the pending question in the session. When the user picks one, run the original question for that person.
6. **Freeze `as_of`** at `2026-12-07 23:59:59` (Dubai) for every test. Never use the database clock.
7. **Keep it as small as possible.** One HTML page, no framework, no build step. No LangGraph, RAG, write tools, multiple agents or HAV code.

## Rules
- **SQL-call cap = 2 per question** (a person lookup plus the query, or one repair). Enforce it in code.
- **Partial approval** means `0 < approved < requested`, whatever the status. **`approved_unpaid_amount`** is a required column in the view.
- **Follow-ups** keep `{person_reference, last QuerySpec}`. "And last year?" changes only what it mentions. Naming a new person replaces the stored one.
- **Grounding:** in this phase, Python writes the answer sentence from a template, using the rows, the resolved person and the resolved period. The LLM is called **once per question**, only to fill in the QuerySpec, plus at most one repair call. That keeps answers deterministic, halves latency, and makes every test measure only "did the model pick the right query?". Letting the LLM phrase the answer can come in a later phase.
- **Active model:** the app uses the LLM currently loaded in LM Studio (from `/api/v0/models`). If several are loaded, it uses `LLM_MODEL` from the environment when that one is loaded, otherwise the first one loaded. Keep only one model loaded while benchmarking.
- **Correct answers come first:** expected results come from independent oracle SQL written by hand over the base tables. Never take them from the agent's own output.
- **When a question fails,** try these in order:
  1. Add or fix a prompt example.
  2. Make an existing primitive more general.
  3. Add a new primitive.

  **Never add a handler for one specific question.** Log every change in `reports/LOG.md` (what failed, what you changed, which option). That log answers "how many functions do we actually need?"

## Steps

### Step 0: Skeleton
Set up `pyproject.toml` with uv and Python 3.12: sqlalchemy 2, pydantic 2, fastapi, uvicorn, httpx, pytest.
```
scripts/generate_data.py  scripts/load_data.py      data/ (git-ignored: CSVs + assistance.db)
app/metrics.py  app/dates.py  app/schema.py  app/compiler.py  app/db.py
app/people.py   app/llm.py    app/agent.py   app/bench.py     app/server.py
web/index.html  (built separately, by the UI agent)
tests/  golden/questions.json  golden/oracle.sql  golden/expected.json  reports/
```
`app/server.py` (FastAPI, port **8765**) serves `web/index.html` at `/` and the API from `API_CONTRACT.md`.

### Step 1: Synthetic data
*(Done.)* The generator, `scripts/generate_data.py`, is the source of truth for the roster and fixtures. It fixed these 7 bugs from the original draft:
1. String timestamps are mixed with `datetime`, which crashes the script. Use `datetime` everywhere.
2. Bulk requests stop at cutoff minus 30 days. Allow them up to cutoff minus 2 days, and keep `decided`/`paid` at or before the cutoff.
3. `PRQ-P001-0011` requests 20000. Change it to 25000.
4. An approved but unpaid row can be left as `pending`. Set its status explicitly.
5. References come from `randint` and can collide. Use a sequence per person.
6. Refunds can land on P002–P006. Exclude all fixtures.
7. A refund date range is empty when `paid_at` is within a day of the cutoff. Skip those rows.

Write timestamps as Dubai local time with no offset.

**Done when:** two runs produce byte-identical CSVs and there are 1,000–2,000 purchases. pytest confirms:
- P001: 9 paid, 47,000 gross, 750 refunded, 46,250 net, 2026 gaps `[45,0,106,153,16]`, average 64.0
- the P002–P006 facts
- `0 ≤ paid ≤ approved ≤ requested`, refunds ≤ paid
- at least one person with 3 or more requests in the last 30 days
- at least one first name shared by 3 or more people (for "which one?")

### Step 2: Database
`scripts/load_data.py` builds `data/assistance.db`: 4 tables plus the views `v_exec_assistance` and `v_exec_people` (Phase 1 guide §2), adapted to SQLite.
**Done when:** pytest gets the same P001 numbers through the views, and a write through the app's read-only connection fails.

### Step 3: Metrics, dates and compiler (no LLM)
- `app/metrics.py`: the metric registry.
- `app/dates.py`: the `DateRange` union and its resolver, with tests for "last June" in January, June and December, "last 5 months", leap day and year boundaries.
- `app/compiler.py`: QuerySpec v1 compiled to SQL. Keep it small for small models:
  - **No `view` field.** Every metric runs over `v_exec_assistance`. Lifetime totals are just `period = all_time`. Aggregates over zero rows return 0 for counts and sums, and NULL for averages and gaps. `v_exec_people` is used only by `app/people.py` for lookups and candidates.
  - **Fields:** `mode` (`aggregate` | `list`), `person`, `metrics` (named, 1–4), `period` (DateRange, default all_time), `filters` (typed: `category`, `subcategory`, `status` only), `group_by` (`none` | `person` | `category` | `subcategory` | `month` | `year`; month and year follow the metric's own date column), `order` (`desc`|`asc`, by the first metric), `limit` ≤ 200, `include_top_ties`.
  - **Not supported yet:** generic column/op filters, comparisons, HAVING, gap rows, zero-filled months.

**Done when:** a hand-written QuerySpec for each of Q001, Q011 and Q031–Q034 returns exactly the oracle answer, and unknown fields or columns are rejected.

### Step 4: Agent + API
- `app/llm.py`: LM Studio client.
- `app/agent.py`: the flow is question, then QuerySpec, then validate (one repair if it fails), then find the person or ask "which one?", then compile, run and answer.
- `app/server.py`: implements `/api/model`, `/api/ask` and `/api/choose`.

**Done when:** the 6 critical questions plus the duplicate-name flow (Q098, and a first-name-only question) work from the page.

### Step 5: Golden answers + bench
- Golden answers: oracle SQL and expected JSON for 15 questions (Q001, Q011, Q016, Q019, Q020, Q031, Q032, Q049, Q060, Q068, Q069, Q071, Q083, Q095, Q098), then grow to all 100.
- `app/bench.py`: runs N questions chosen at random with a seed, compares the rows against the expected results, and writes `reports/<date>_<model>_<thinking>_<n>q.md`. Each report holds the model, thinking setting, seed, score, and for every question: the question, expected, actual answer, pass/fail with reason, QuerySpec, SQL and time.
- API: `/api/questions`, `/api/bench`, `/api/reports`.

**Then the loop:** run, read the report, fix (following the rule above), log the change, and run again. Hold back 20 reworded questions you never tune against, as the honest final score.

## Phase 1 (now): the engine passes the gates
**Target:** qwen3.5-4b or qwen3.5-9b, both well under 2 s per question.

**Thinking modes, ChatGPT-style:** **Instant** (the default, no thinking), **Medium** (200 reasoning tokens) and **High** (500). The user chooses; the app always starts on Instant. The gate matrix runs all three, plus `adaptive` as an internal experiment. Target: Instant under 1 s on at least 95% of questions. Expected final picks: the 9B on Instant, or the 4B on Medium. **Quality comes first; speed is a close second.**
- LM Studio has no native cap on thinking; `max_tokens` cuts off the answer too. So the budget is applied in our own code: stream the reasoning, stop after N tokens, then make one no-thinking call that includes those notes and produces the QuerySpec.
- Unlimited thinking is dropped. The 9B averaged 87 s per question with it, and it gained nothing.
- The answer we want from this experiment: does a small budget buy accuracy that prompt and schema work can't, and what does it cost in time?

| Gate | Questions | Pass rule |
|---|---|---|
| G1 | 10 (seeded) | At least one model and budget scores 10/10, with **0 wrong numbers** |
| G2 | 20 | Same |
| G3 | 50, plus 20 reworded questions held back from tuning | 50/50, ≥ 90% on the held-back questions, and 0 wrong numbers. A miss must come out as "I can't answer that yet" or a clarifying question, never a confident wrong answer. |

Average latency gets reported per model and budget. Claude gives the go-ahead after G3.

## Phase 2a (next, before the gates): the data = the screens
`Plan/DESIGN.md` §5 lists every field the screens show. Those fields are the data model. Decisions (Claude's defaults):
- **Category:** `work` becomes **`office`** (shown as "Office").
- **Statuses:** `pending` (requester sees "In Progress", approver sees "Pending"), **`on_hold`**, `approved`, `paid`, `rejected`, `cancelled`.
  - `partially_approved` stops being a status. It becomes a derived flag: `approved < requested`.
- **People:**
  - add `emirates_id`, fake, in the format `784-YYYY-NNNNNNN-C`. Masked in answers; usable as a lookup key.
  - add `nationality`. Stored and filterable; never part of any score.
  - add `photo_url`, nullable. The UI falls back to initials.
- **Requests:**
  - `reference` changes to the format `AssistanceReq/YYYY/MM/NNNN`.
  - add `created_by` (3–4 fictional data-entry officers) and `decided_by` (approver).
  - add `payment_voucher` `PV/YYYYMM/NNN` on paid requests.
  - add an `attachments` table, empty until Phase 2b.
- Regenerate the data, rebuild the expected answers, then run the gates on the final data. That way we tune once.

## Every answer comes with proof (backend now, UI in Phase 3)
The Sheikh asks "what did we give him?". The answer says "9 grants, AED 47,000 in the last 2 years", and the UI immediately shows the evidence. The backend adds two fields to every AskResult (see `API_CONTRACT.md`):
- **`evidence`**: the request records behind the number (reference, date, type, amounts, status, voucher, attachments), up to 20. It's fetched with the same filters as the answer. This is deterministic, needs no LLM, and doesn't count against the 2-call cap.
- **`block`**: which visual to show, chosen by Python from the QuerySpec's shape, never by the LLM. The catalogue reuses HAV's `GENERATIVE_UI.md` idea:

  | Query shape | Block |
  |---|---|
  | single value | `kpi` |
  | group by person, subcategory or category | `bar` (`donut` when `show_share`) |
  | group by month or year | `line` |
  | list or gaps mode | `timeline` |
  | anything else | `table` |

## Phase 2: richer synthetic data (after the gates)
- **Household profile per person, all synthetic:** marital status, number of children, age, occupation, monthly income, debts and loans (with amount), medical situation, housing.
  - **Need features feed the score:** marital status, single parent, number of children, age, income versus household size, debts, medical situation, job loss, marriage costs, story strength and documents attached.
  - **Gender, religion, ethnicity and nationality can be stored, but they never feed the score.** They're used to audit it: approval rates per group are checked so the model can be shown not to treat people differently when their need is equal.
  - **Any real program rule** (for example "this fund is zakat") is an explicit, written eligibility rule set by the office. It's shown to the approver, never learned silently by the model.
- **Supporting documents attached to requests:** school fee invoices, medical reports, accident photos and repair quotes, loan letters, termination letters.
  - About 90 images, made as 10 three-by-three grids (Higgsfield) and sliced into tiles.
  - Fictional only: no real logos or institutions, and a "SAMPLE" watermark.
  - Requests link to them through an `attachments` table.
- **A pre-check model:** a small classifier (logistic regression or a gradient-boosted tree, scikit-learn) trained on past approved and rejected decisions, using need-based features.
  - It *suggests*: "similar to requests you approved", with the top reasons and a confidence.
  - It never decides; the Sheikh approves.
  - The decision labels in synthetic data come from a generator rule plus noise, so this demonstrates the pipeline. It says nothing about real-world accuracy.
- **Scale:** probably around 300 people and 4,000 requests (today: 80 and about 1,200). Regenerate, then re-run the gates.

## Phase 3: the demo app
- **Stack:** React + Vite, a mobile web view (not iOS), built from `Plan/DESIGN.md`. It talks to the same backend. The UI agent (Codex CLI, Luna, high effort) builds it.
- **Audio first:** push to talk, then speech-to-text (local, Whisper-class, English and Arabic), then `/api/ask`, then the answer spoken back.
- **Two switches, as in HAV:**
  - **Model:** Local (Qwen in LM Studio) or Cloud (**Codex CLI**, signed in on this machine).
  - **Audio:** Local (Whisper for speech-to-text; Kokoro for English speech, macOS Arabic voice for Arabic) or Cloud (**Google Cloud STT and TTS**).
  - **No OpenAI API anywhere.** The Google keys are in `.env` (git-ignored), copied from `.env.hav` at the user's request.
- **Where it runs:** for now, a desktop browser in phone format (Chrome DevTools device mode, or the centred phone frame). Later: the web app hosted on Vercel + Supabase (Postgres, which works through SQLAlchemy), and then a native iOS build.
- **The answer screen:** shows the spoken answer, then the `block` visual, then evidence cards. Tapping a card opens the request and its documents.

## Not in this phase
Real data, Postgres, writes, and native iOS. After the project is accepted, write a trimmed study notebook.
