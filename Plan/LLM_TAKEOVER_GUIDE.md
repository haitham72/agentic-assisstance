# People Assistance — Greenfield LLM Takeover Guide (Start Small, Cloud-First)

- **Purpose:** Handover guide for the main coding LLM taking over `G:\Haitham\VsCode\agentic assisstance app`.
- **Companion Domain Specs (Read First):**
  - Architecture & 100-question frozen benchmark: [`PEOPLE_ASSISTANCE_PHASE1_GUIDE.md`](PEOPLE_ASSISTANCE_PHASE1_GUIDE.md)
  - Deterministic generator & P001–P006 fixtures: [`synthetic-data.md`](synthetic-data.md)
  - Visual domain context only (out of scope for Phase 1 UI): `design/*.jpg`
- **Hard Boundary:** Completely independent greenfield project. Do **not** touch HAV (`HHAV - His higness agentic vehicles`), HAV Docker Postgres (`5433`), or HAV preview/live ports (`8000`, `8001`, `5173`, `5180`, `8010`, `8021`). Never read or print `.env*`.

---

## 1. Non-Negotiable Architecture Rules (Distilled From HAV + 6-Model Eval)

### 1.1 Cloud Model Only — Local Models Explicitly Rejected
Empirical PostgreSQL benchmarking across 6 models on HAV's 2-view purchase/budget schema (`v_exec_purchases`, `v_exec_budgets`) proved:
- **Local models (`Qwen 4B`, `Qwen 9B`, `Qwen 3.5-9B`, `Gemma 4 12B`, `Bonsai 27B`):** **0/5** passed a standard top-1-spender-per-department test cleanly in Postgres. Small local models hallucinate undefined aliases, produce silent M×N join fan-outs, aggregate `boolean` with `MAX()` or mix `MAX()` with ungrouped columns, and waste 15–47 s on Thinking loops that regress accuracy.
- **Cloud models (`Gemini Flash / Luna Light`, `GPT Medium`, `Claude Sonnet`):** Achieved clean, fan-out-free PostgreSQL on the first pass.
- **Decision:** Configure a **fast cloud LLM** via environment (`LLM_PROVIDER` / `LLM_MODEL`, `temperature=0.0`, thinking off/low). Local small models are rejected for analytical query generation in this project.

### 1.2 One Tool (`analytics_query`) — Server-Compiled Parameterized SQL
```
User question (EN / AR)
  → 1 Cloud LLM call → typed `analytics_query` JSON (`QuerySpec`, Pydantic v2)
  → Python allowlist validator + `psycopg.sql.Identifier` compiler (server-bound params)
  → `v_exec_assistance` / `v_exec_people` as read-only `assistance_ro` (`statement_timeout = 3s`)
  → Verified rows + totals → concise factual answer
```
- **Exact tool count: `1` (`analytics_query`).** Never emit raw free-form SQL from the model in Phase 1.
- **No HAV complexity:** No keyword routers, no specialist silos, no LangGraph graphs, no vector DB/RAG, no multi-agent swarms, no answer cache masking bugs, and no 16-step retry chains.
- **Hard 2-SQL-call cap enforced in Python:** Normal analytics runs in **1** SQL call (`<= 2` max only for `name_ilike` identity resolution or 1 bounded compiler-error repair, never a loop).
- **Isolated Local Supabase:** Run `supabase init` with distinct `project_id = "people-assistance"` and unoccupied local ports (e.g., `54421–54429`) so existing Docker/Supabase instances remain untouched.

---

## 2. Six Real Bugs Caught in `Plan/synthetic-data.md` (Fix Before Seeding!)

Inspect and fix these **6 verified defects** when turning [`synthetic-data.md`](synthetic-data.md) into `scripts/seed_data.py`:

| # | Location in `synthetic-data.md` | Bug | Required Fix in `scripts/seed_data.py` |
|---|---|---|---|
| **1** | Lines `347`, `358` | `fixture_rows()` stores `requested_at` as `str`, while `bulk_rows()` stores `datetime`. Line `347` does `r["requested_at"][:4]`, throwing `TypeError: 'datetime.datetime' object is not subscriptable` on bulk rows. | Store `datetime` objects uniformly across both `fixture_rows()` and `bulk_rows()`, compute `str(r["requested_at"].year)`, and format ISO strings only when writing CSV/DB. |
| **2** | Line `296` | `CUTOFF - timedelta(days=30)` prevents any bulk row from being generated in `2026-11-08 .. 2026-12-07`, starving `Q032` (MTD top beneficiary), `Q043` (MTD paid), and `Q082` (`>= 3` requests in last 30 days). | Generate bulk requests up to `CUTOFF - timedelta(days=2)` while clamping `decided_at` and `paid_at <= CUTOFF`, and ensure rolling-30-day (`>= 3` requests) and Dec 2026 paid coverage exist in fixtures or bulk. |
| **3** | Lines `229`, `520` | `PRQ-P001-0011` has `requested=20000` (even though line `520` labels it `> AED 20,000`), which fails `Q085` strict `requested_amount > 20000`. | Change `PRQ-P001-0011` `requested` to `25000.00` (or add a strict `> 20000` 2026 row for `P001`) so `Q085` returns deterministic rows. |
| **4** | Lines `174`, `191-192` | In `make_status_row()`, if `paid <= decided`, early `return row` leaves `status = "pending"` despite `decided_at IS NOT NULL` and `approved > 0`, breaking the DB `pending has no decision` invariant. Also line `174` can push `decided` past `CUTOFF`. | Clamp `decided <= CUTOFF`, and explicitly set `row["status"] = "partially_approved" if approved < requested else "approved"` before returning when unpaid. |
| **5** | Line `307` | `f"PRQ-{ref}-{random.randint(1000,9999)}"` can collide across ~1,400 rows and violate `UNIQUE(reference)`. | Replace `randint` with a deterministic sequential counter per person (`PRQ-{ref}-{seq:04d}` starting after fixture rows). |
| **6** | Lines `314`, `322` | `bulk_refunds()` excludes only `"P001"` (`314`) and executes `r["paid_at"] + timedelta(days=1)` (`322`). If `random.sample` picks `P002`, `P003`, `P005`, or `P006` (whose `paid_at` is a `str`), Python crashes with `TypeError`. | Exclude all pinned fixtures (`P001–P006`) from `bulk_refunds()` **and** normalize all timestamps to `datetime`. |

---

## 3. PostgreSQL & Security Invariants (Never Repeat HAV Bugs)

1. **PostgreSQL Syntax & Grain Traps:**
   - **Never call `MIN()` or `MAX()` on `uuid` or `boolean` columns** — Postgres rejects both (`MAX(uuid)` throws; use `BOOL_OR(...)` for booleans and `GROUP BY person_id` / `MAX(name_en)` for people).
   - **Pre-aggregate `refunds` inside `v_exec_assistance`** (`SUM(amount)` grouped by `purchase_id` through `app.as_of`) before joining `purchases`, eliminating join fan-out.
   - **Never store `budgets.allocated_amount` on a request-grain view** (`v_exec_assistance`).
   - Empty set aggregates must return `0` for `COUNT` / `COALESCE(SUM(...), 0)` and `NULL` for undefined averages (`< 2` events → `NULL` gap, `old = 0` → `NULL` `pct_change`).
2. **Server-Owned Time & `app.as_of`:**
   - Set one transaction-local GUC per turn: `SELECT set_config('app.as_of', %s, true)` defaulting to `2026-12-07T23:59:59+04:00` in Phase 1 benchmarks.
   - All calendar truncation uses `(ts AT TIME ZONE 'Asia/Dubai')::date` and half-open `[start, end)` bounds. **Never call `now()` or `CURRENT_DATE` in user analytics.**
3. **Read-Only DB Boundary (`assistance_ro`):**
   - `REVOKE ALL` on base tables (`people`, `budgets`, `purchases`, `refunds`) from `assistance_ro`; `GRANT SELECT` **only** on `v_exec_assistance` and `v_exec_people` (regular views running with owner read privileges, no `security_invoker`). Verify in pytest via `has_table_privilege('assistance_ro', tbl, 'SELECT') = false`.
   - In `app/analytics.py`, execute inside an explicit read-only transaction enforcing:
     - `SELECT current_user = 'assistance_ro'` (fail closed)
     - `SET LOCAL TRANSACTION READ ONLY`
     - `SET LOCAL jit = off`
     - `SET LOCAL statement_timeout = '3s'`
     - `SET LOCAL lock_timeout = '500ms'`
     - `SET LOCAL search_path = pg_catalog, public`
     - Quote only allowlisted columns/views via `psycopg.sql.Identifier`; bind all literals as `%s` parameters; fetch `limit + 1` (max `200`, detect `rows_truncated`).
4. **Prompt & Grounding Guardrails:**
   - System prompt (`app/system_prompt.md`): **2,000–5,000 tokens** (aim ~3,000), containing roles, view grains, metric/date rules, duplicate-name clarification rule (`P005`/`P006` *Sara Al Hashimi*), explicit rule ***"Do NOT add a period filter unless the user requests a period"***, and **24 Pydantic-validated `QuerySpec` JSON examples**.
   - **Two-channel result & number grounding:** Send at most top 25 rows + totals/truncation flag to the LLM; keep full <= 200 rows for CLI/caller. Verify every numeric claim in the final reply comes directly from the executed SQL result.

---

## 4. Start-Small Phased Execution Roadmap (`M0` → `M4`)

Execute strictly in order, verifying each milestone gate before moving to the next:

| Milestone | Scope | Exit Gate |
|---|---|---|
| **M0 · Data & Isolated Supabase** | `supabase init` (`people-assistance`, unoccupied ports), `001_tables.sql`, `002_views.sql` (`v_exec_assistance`, `v_exec_people`, `app.as_of`, `assistance_ro` role + `REVOKE` base tables), fixed `scripts/seed_data.py`. | Reproducible CSVs + DB load (`1,000–2,000` purchases); P001 verified (`9` paid, `47,000` gross, `750` refunded, `46,250` net, `2026` gaps `{45, 0, 106, 153, 16}` avg `64.0`); P002–P006 verified; `has_table_privilege = false` for `assistance_ro` on base tables. |
| **M1 · Compiler & Runner (No LLM)** | `app/schema.py` (strict Pydantic `QuerySpec`) + `app/analytics.py` (identifier allowlist, period windows, `LAG` gap SQL, `fill_months` zero-fill spine, `include_top_ties` `RANK()`, `derived` arithmetic, `HAVING`, `limit<=200+1` truncation, `assistance_ro` session guards). | `pytest tests/test_analytics.py` (`>= 30` unit + live Supabase integration tests passing, covering injection/allowlist rejection, timeout, truncation, ties, gaps, and empty/zero cases). |
| **M2 · Cloud Agent CLI** | `app/system_prompt.md` (measured 2k–5k tokens + 24 validated JSON `QuerySpec` examples) + `app/agent.py` (cloud LLM client, `analytics_query` only, hard 2-call cap, session context for follow-ups, interactive terminal CLI). | Token count verified (`2,000–5,000`); interactive answers verified on the 6 critical checks (`P001` lifetime/YTD interval, top beneficiary this year/month/last year/last month) in `<= 2` SQL calls each. |
| **M3 · Fast 15-Question Smoke Gate** | Freeze base-table oracle SQL for **15 primitive-covering questions** first (`Q001, Q011, Q016, Q019, Q020, Q031, Q032, Q049, Q060, Q068, Q069, Q071, Q083, Q095, Q098`) — covers lifetime, intervals, 1-event/0-event NULLs, ties, zero-fill months, ratios, partial approval, approval rate, YTD vs prior YTD, grouped `HAVING`, Arabic, and duplicate-name clarification. | **`15 / 15` pass** uncached (`<= 2` SQL calls/question, exact numeric/chronology/tie parity against independent SQL) before running the full 100. |
| **M4 · Full 100-Q + 20 Paraphrases & Stop** | Complete `tests/golden_questions.json`, `tests/golden_sql.sql`, and `tests/expected_results.json` for all 100 questions + `20` withheld paraphrases, uncached at frozen `app.as_of = 2026-12-07 23:59:59+04:00`. | **`100 / 100`** target + paraphrase report with per-question SQL, SQL-call count, p50/p95 latency, and failure attribution. **STOP** (no UI until Phase 2 approval). |

---

## 5. Exact Copy-Paste Prompt for the Next Main LLM Session

```text
You are taking over a fresh greenfield project in `G:\Haitham\VsCode\agentic assisstance app`: **People Assistance (Phase 1 Agentic SQL)**.

Read these three files in full before touching anything:
1. `Plan/LLM_TAKEOVER_GUIDE.md`
2. `Plan/PEOPLE_ASSISTANCE_PHASE1_GUIDE.md`
3. `Plan/synthetic-data.md`

Non-negotiable rules:
- Use a configured CLOUD LLM only (local 4B–27B models are rejected).
- One typed tool only: `analytics_query` (Pydantic `QuerySpec` -> server-compiled parameterized SQL over `v_exec_assistance` and `v_exec_people` as read-only `assistance_ro`). Hard 2-SQL-call cap in Python. No raw LLM SQL, no keyword routers, no UI, no LangGraph, no vector DB.
- Keep everything isolated from existing local apps/databases (distinct Supabase `project_id = "people-assistance"` and free local ports; never touch Docker port 5433 or ports 8000/8001/5173/5180).

Start small with **Milestone M0** only right now:
1. Initialize the isolated local Supabase project (`001_tables.sql`, `002_views.sql`).
2. Build `scripts/seed_data.py` by fixing all 6 bugs documented in `Plan/LLM_TAKEOVER_GUIDE.md` §2.
3. Seed the DB and run real PostgreSQL verification queries proving: row counts, P001/P002–P006 fixture invariants, gap math (`avg_gap = 64.0`), refund conservation, and `has_table_privilege('assistance_ro', base_table, 'SELECT') = false`.
4. Report exact verified commands and SQL outputs, then STOP for review before M1.
```
