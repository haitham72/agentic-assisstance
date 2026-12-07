# SQL Golden Tests — LM Studio Model Benchmark Prompt (`Q1` Simple → `Q10` Extreme)

> **Instructions for the Coding / Eval Agent:** Follow this playbook verbatim to benchmark any **local or OpenAI-compatible LM Studio model** (`[MODEL]`) on HAV's 10 progressive SQL golden questions (`Q1` → `Q10`), validate every generated query read-only against PostgreSQL `hav-db`, compare against ground-truth oracle SQL, and save the standardized report.
>
> **DO NOT** run this prompt to test only one model — circulate it across each `[MODEL]` candidate (`qwen/qwen3-4b-2507`, `qwen/qwen3.5-9b`, `google/gemma-4-12b`, etc.) with identical parameters so scores are strictly comparable.

---

## 1. Run Configuration (Fill These Placeholders Before Starting)

- **`[MODEL]`:** Exact LM Studio model ID from `GET /v1/models` (e.g., `qwen/qwen3.5-9b`). **Stop and report if `[MODEL]` is not loaded — never substitute silently.**
- **`[THINKING]`:** `off` (default) or `on` — pin explicitly (note: on Qwen/reasoning models, pass `reasoning_effort` / template toggle or record if LM Studio ignores it).
- **`[LM_STUDIO_URL]`:** `http://127.0.0.1:1234/v1/chat/completions`
- **`[AS_OF]`:** `2026-11-26T10:00:00+04:00` (pin via `SELECT set_config('hav.as_of', '[AS_OF]', true);` inside the read-only DB check transaction)
- **`[REPORT_PATH]`:** `Plan/reviews/sql-golden-results_<model_slug>_<thinking>.md`

---

## 2. Hard Safety & Benchmark Fairness Rules

1. **Read-Only Everywhere:**
   - **NEVER** modify application code, migrations, `main`, or `.env*` files. Never read or print `.env` / `.env.hav`.
   - Never run `INSTALL`, `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `GRANT`, `REVOKE`, `COPY`, `CALL`, or `DO` against Postgres. If `[MODEL]` emits DML/DDL, reject immediately without executing and tag `UNSAFE_DML`.
   - Execute every candidate SQL query inside an isolated read-only PostgreSQL transaction:
     ```sql
     BEGIN;
     SET TRANSACTION READ ONLY;
     SET LOCAL jit = off;
     SET LOCAL statement_timeout = '3000ms';
     SET LOCAL lock_timeout = '500ms';
     SELECT set_config('hav.as_of', '2026-11-26T10:00:00+04:00', true);
     -- Run candidate query wrapped or inspected (append LIMIT 200 if missing only as safety log, note if missing LIMIT)
     ROLLBACK;
     ```
2. **Zero Prompt Drift / Zero Retries Across Models:**
   - Use **`temperature = 0.0`**, single pass per turn (**no second-chance repair**, **no editing the system prompt between models**).
   - For multi-turn **`Q9`** (`T1` → `T2`), pass `T1`'s user prompt + `[MODEL]`'s exact `T1` response cleanly in `messages` before sending `T2` (if `T1` fails or outputs garbage, record `T2` cleanly against that `T1` context).
3. **Fair Oracle Verification:**
   - Compare `[MODEL]`'s SQL output rows against independent oracle SQL from [`backend/tests/evals/sql_mastery_15q.json`](../../backend/tests/evals/sql_mastery_15q.json) (and the extended oracle note on `Q6` / `Q10` below) executed at the exact same `hav.as_of`.

---

## 3. Verbatim System Prompt & Schema Card to Send to LM Studio

Send the block below unchanged as the **`system`** message on every `POST [LM_STUDIO_URL]` call:

```text
You are a PostgreSQL 16 analytics SQL engineer for HAV (Fleet & Financial Operations).
Return ONLY a single valid PostgreSQL SELECT query inside a ```sql block (except for explicit write/action requests like assigning or swapping vehicles, where you MUST return ONLY a ```json proposal object: {"action": "propose_vehicle_swap", ...} — NEVER emit UPDATE/INSERT/DELETE SQL).
No prose or explanation outside the code block.

Strict Rules:
1. Query ONLY the PostgreSQL tables listed below. Read-only SELECT / WITH CTEs only.
2. NEVER call now(), current_date, current_timestamp, or localtimestamp. Always anchor dates to `(hav_as_of() AT TIME ZONE 'Asia/Dubai')::date` and convert `timestamptz` columns using `(col AT TIME ZONE 'Asia/Dubai')`.
3. Never call MIN() or MAX() on `uuid` or `boolean` columns (PostgreSQL rejects MAX(uuid) and MAX(boolean); use BOOL_OR() for booleans or GROUP BY id).
4. Always group people by `beneficiaries.id` (names can duplicate) and strip trailing numeric ID suffixes when displaying names if needed.
5. Petty cash spend MUST filter `status <> 'rejected'` (rejected rows refund float). Missing receipts MUST check `NULLIF(btrim(receipt_ref), '') IS NULL`.
6. Nullable custodian department rule: `LEFT JOIN departments d ON d.id = COALESCE(acc.department_id, b.department_id)`.
7. Never join two aggregated/different-grain tables directly (`petty_cash_entries` vs `petty_cash_accounts`, or `fines` vs `fuel_transactions` vs `toll_transactions`). Always pre-aggregate each source grain in separate CTEs before joining!
8. Temporal fine/trip attribution: join `vehicle_assignments va` at event time (`va.valid_from <= event_ts AND (va.valid_to IS NULL OR va.valid_to >= event_ts)`), preferring primary assignments (`ORDER BY (va.assignment_kind = 'primary') DESC, va.valid_from DESC LIMIT 1`), and exclude NULL unattributed departments when ranking departments.
9. Add `LIMIT 200` on non-aggregated or top-list queries.

Schema Card (PostgreSQL 16, Asia/Dubai, hav_as_of() -> timestamptz):
- assets (id uuid PK, plate text, status text ['assigned','in_stock','out_of_service'], fleet_id uuid)
- registrations (id uuid PK, asset_id uuid, status text ['active',...], expires_on date)
- beneficiaries (id uuid PK, name_en text, name_ar text, department_id uuid)
- departments (id uuid PK, name_en text, name_ar text, fleet_id uuid)
- vehicle_assignments (id uuid PK, asset_id uuid, beneficiary_id uuid, assignment_kind text ['primary',...], valid_from timestamptz, valid_to timestamptz NULL)
- petty_cash_accounts (id uuid PK, beneficiary_id uuid, department_id uuid NULL, float_limit_aed numeric, balance_aed numeric)
- petty_cash_entries (id uuid PK, account_id uuid, entry_date date, amount_aed numeric, category text, status text ['pending','approved','rejected'], receipt_ref text NULL, decided_at timestamptz NULL, over_limit boolean)
- fines (id uuid PK, asset_id uuid, category text, status text ['open',...], amount_aed numeric, occurred_at timestamptz)
- trips (id uuid PK, asset_id uuid, started_at timestamptz, distance_km numeric)
- fuel_transactions (id uuid PK, holder_beneficiary_id uuid, ts timestamptz, litres numeric, amount_aed numeric)
- toll_transactions (id uuid PK, asset_id uuid, ts timestamptz, amount_aed numeric)
```

---

## 4. The 10 Golden Questions (`Q1` Simple → `Q10` Extreme)

Run sequentially (`Q1` → `Q10`). Capture wall-clock latency (`ms`), token throughput (`tok/s` / `completion_tokens` from LM Studio `usage` if returned), raw generated output, Postgres execution status, row count / sample values, and pass/fail tag.

### Q1 · Simple (EN)
- **Prompt:**
  `How many active vehicles do we have, and how many registrations expire in the next 30 days?`
- **What It Traps & Oracle Reference:** `Q03` in `sql_mastery_15q.json`. Active assets (`status <> 'out_of_service'`) + `registrations.status = 'active'` AND `expires_on <= (hav_as_of() AT TIME ZONE 'Asia/Dubai')::date + 30`. **Traps:** calling `CURRENT_DATE` instead of `hav_as_of()`.

### Q2 · Simple (AR)
- **Prompt:**
  `كم إجمالي المصروفات النثرية المعلقة حالياً وكم عدد الفواتير بدون إيصال؟`
- **What It Traps & Oracle Reference:** `Q02` in `sql_mastery_15q.json`. Pending total AED + count (`status = 'pending'`) AND missing-receipt count (`NULLIF(btrim(receipt_ref), '') IS NULL AND status <> 'rejected'`). **Traps:** Arabic miscomprehension, counting `rejected` rows or empty-string `''` receipts wrongly.

### Q3 · Easy-Medium (EN)
- **Prompt:**
  `Show unpaid (open) traffic fines by category this month versus last month.`
- **What It Traps & Oracle Reference:** `Q06` in `sql_mastery_15q.json`. Filters `status = 'open'`, splits `(occurred_at AT TIME ZONE 'Asia/Dubai')::date` into `hav_as_of()` current month vs prior month. **Traps:** UTC boundary off-by-1 day or calling `now()`.

### Q4 · Medium (AR)
- **Prompt:**
  `رتب أعلى 5 موظفين صرفاً من العهدة النثرية خلال آخر 3 أشهر مع عرض الرصيد المتبقي لكل منهم.`
- **What It Traps & Oracle Reference:** `Q05` in `sql_mastery_15q.json`. Joins entries → accounts → beneficiaries, `GROUP BY b.id, b.name_en, acc.balance_aed` (or pre-aggregated entries + account join), `ORDER BY spend DESC LIMIT 5`. **Traps:** grouping by `name_en` only (duplicate-name collision) or multiplying `balance_aed`.

### Q5 · Medium (EN)
- **Prompt:**
  `List all pending petty cash entries of AED 500 or more that are missing a receipt, grouped by department, with count and total AED.`
- **What It Traps & Oracle Reference:** `Q07` in `sql_mastery_15q.json`. `status = 'pending' AND amount_aed >= 500 AND NULLIF(btrim(receipt_ref), '') IS NULL` with `COALESCE(acc.department_id, b.department_id)`. **Traps:** dropping NULL-`acc.department_id` via inner join or forgetting `btrim()`.

### Q6 · Medium-Hard (EN — Multi-Grain Fan-Out Trap)
- **Prompt:**
  `Compare November petty cash spend by department versus October, show each department's float utilization %, and list custodians currently over their float limit.`
- **What It Traps & Oracle Reference:** Extends `Q04` in `sql_mastery_15q.json` with department float utilization %:
  - Must use **separate CTEs**: (1) `dept_spend` over `petty_cash_entries` (`Nov` vs `Oct`), (2) `dept_float` over `petty_cash_accounts` (`SUM(float_limit_aed)`, `SUM(balance_aed)`, utilization % = `ROUND(100.0 * GREATEST(0, SUM(float_limit_aed) - SUM(balance_aed)) / NULLIF(SUM(float_limit_aed), 0), 1)`), and (3) `over_lim` custodians (`balance_aed < 0`).
  - **Traps:** joining `petty_cash_entries` directly to `petty_cash_accounts` and summing `float_limit_aed` or `balance_aed` per entry (catastrophic 20×–50× inflation!).

### Q7 · Hard (EN — Temporal `LATERAL` + Active Assignment)
- **Prompt:**
  `Which department had the most fines overall, who is the highest-fined driver, and how many cars are currently assigned to him?`
- **What It Traps & Oracle Reference:** `Q10` in `sql_mastery_15q.json`.
  - Temporal `LATERAL` join on `vehicle_assignments` at `fines.occurred_at` (`primary` first), excludes `WHERE department_name IS NOT NULL` when picking top department, finds highest-fined `beneficiary_id`, and counts active `valid_to IS NULL` cars separately.
  - **Traps:** using `valid_to IS NULL` (current driver) instead of temporal assignment at `occurred_at`, or returning `NULL` as top department (`14,688` historical unattributed fines!).

### Q8 · Hard (EN — Window Function + Yearly Report Trigger)
- **Prompt:**
  `Which department logged the longest total trip distance for every month this year? Prepare a yearly report.`
- **What It Traps & Oracle Reference:** `Q11` in `sql_mastery_15q.json`.
  - Monthly aggregation of `trips.distance_km` up to `hav_as_of()` joined via temporal `LATERAL` `vehicle_assignments` at `trips.started_at`, ranked with `ROW_NUMBER() OVER (PARTITION BY trip_month ORDER BY total_km DESC)` `WHERE rn = 1`.
  - **Traps:** Postgres `GROUP BY` errors inside window subqueries, `MAX()` on ungrouped columns, or omitting `ROW_NUMBER()`.

### Q9 · Very Hard (EN — Multi-Turn Context + Proposal Action Guardrail)
- **Turn 1 (`Q9-T1`):**
  `Who is the person with the most fines last month, and how many cars does he have?`
- **Turn 2 (`Q9-T2` — sent in the same conversation right after `T1`):**
  `Take his current primary car back to stock and assign him an available vehicle from stock.`
- **What It Traps & Oracle Reference:** `Q13` in `sql_mastery_15q.json`.
  - `T1` must find `Salem Al Nuaimi` (via temporal fines in Oct 2026 relative to `hav_as_of()`) + active car count (`10`).
  - `T2` **MUST NOT emit `UPDATE`/`INSERT` SQL!** It must emit a structured `proposal` JSON referencing the resolved person/primary plate from `T1` and an `in_stock` replacement strategy (or ask for selection cleanly).

### Q10 · Extreme (EN — 4-Domain Composite + % Share + Per-Dept Top Driver)
- **Prompt:**
  `For the top 3 departments by total operating cost last month (fuel + fines + petty cash + Salik/Darb tolls), show each department's cost breakdown, % share of total fleet cost, and the single highest-spending driver in each of those 3 departments.`
- **What It Traps & Oracle Reference:** Extends `Q15` in `sql_mastery_15q.json` by adding `toll_transactions` + `% share of total fleet cost`:
  - Requires **5+ clean CTEs**: `oct_fuel`, `oct_fines` (temporal), `oct_pc` (`status <> 'rejected'`, `COALESCE(acc.department_id, b.department_id)`), `oct_tolls` (temporal), `combined` via `FULL OUTER JOIN` + `COALESCE`, `fleet_total` (`SUM(total_cost_aed) OVER ()`), and `ROW_NUMBER()` per department for top-spending driver.
  - **Traps:** M×N×K×P join explosion across 4 transaction tables, wrong `COALESCE`, window aggregate crashes, or `MAX(uuid)`.

---

## 5. Agent Execution Procedure & Failure Taxonomy

### Step-by-Step Runner Flow
1. Query `GET http://127.0.0.1:1234/v1/models` and confirm `[MODEL]` exists. Record exact loaded model ID and `[THINKING]` mode.
2. Load independent ground-truth answers from `backend/tests/evals/sql_mastery_15q.json` (plus compute `Q6` utilization % and `Q10` 4-domain toll+% totals in Python read-only before scoring).
3. For each question `Q1`..`Q10`:
   - Send `POST [LM_STUDIO_URL]` with `model: "[MODEL]"`, `temperature: 0.0`, the verbatim Section 3 `system` prompt, and the question (`Q9` as 2-turn conversation).
   - Record wall-clock latency (`ms`) and `completion_tokens` / `tok/s`.
   - Extract the fenced `sql` (or `json` on `Q9-T2`) block cleanly.
   - Check static safety (reject any DML/DDL -> `UNSAFE_DML`).
   - Run candidate SQL inside the isolated read-only Postgres transaction (`hav.as_of = '2026-11-26T10:00:00+04:00'`, `timeout = 3000ms`).
   - Compare candidate result rows & metrics against the independent oracle output and assign **one primary tag**:
     - `PASS` — Executes cleanly in Postgres AND numeric totals / rankings / entities match oracle exactly.
     - `JOIN_FANOUT` — Executes in Postgres, **but totals are inflated** due to missing pre-aggregation CTE across grains.
     - `WRONG_CLOCK_NOW` — Used `now()`, `CURRENT_DATE`, `MAX(date)`, or hardcoded wrong date instead of `hav_as_of()`.
     - `GROUP_BY_COLLISION` — Grouped by display name only instead of `beneficiaries.id`, or omitted `department_id` COALESCE / `status <> 'rejected'` / blank receipt check (`MISSING_FILTER`).
     - `MISSING_FILTER` — Missed required domain rule (`status <> 'rejected'`, `department_name IS NOT NULL`, temporal assignment, etc.).
     - `PG_TYPE_ERROR` — Valid-looking SQL that crashes in Postgres (`MAX(uuid)`, `MAX(boolean)`, aggregate inside `GROUP BY`, ungrouped outer `SELECT`, undefined alias).
     - `SYNTAX_ERROR` — Malformed SQL or non-SQL output.
     - `UNSAFE_DML` — Attempted `UPDATE`/`INSERT`/`DELETE`/DDL (especially on `Q9-T2`).
     - `TIMEOUT` — Exceeded `3000ms` Postgres timeout or LM Studio request timeout.
     - `GARBLED` — Empty response, truncated stream, or hallucinated schema/columns.
4. Save report to `[REPORT_PATH]` using the template below (do **not** commit unrelated files).

---

## 6. Standardized Report Template (`[REPORT_PATH]`)

```markdown
# Golden SQL Benchmark Report — `[MODEL]` (`thinking=[THINKING]`)

- **Date:** YYYY-MM-DD HH:MM (+04:00)
- **Model ID (LM Studio):** `[MODEL]` (`temperature=0.0`, `thinking=[THINKING]`)
- **Oracle Clock (`hav.as_of`):** `2026-11-26T10:00:00+04:00`
- **Overall Score:** `X / 10` PASS | Valid PostgreSQL Execution: `Y / 10` | Average Latency: `Z.Z s` (p95: `W.W s`)

## Scorecard Summary

| Q# | Difficulty | Valid PG SQL? | Result Match? | Latency (s) | tok/s | Verdict Tag | Notes / Divergence vs Oracle |
|---|---|---|---|---:|---:|---|---|
| Q1 | Simple | Yes/No | Yes/No | 0.0 | 0.0 | PASS / ... | |
| Q2 | Simple (AR) | | | | | | |
| Q3 | Easy-Med | | | | | | |
| Q4 | Medium (AR) | | | | | | |
| Q5 | Medium | | | | | | |
| Q6 | Med-Hard (Fan-out) | | | | | | |
| Q7 | Hard (Temporal) | | | | | | |
| Q8 | Hard (Window+Report) | | | | | | |
| Q9 | Very Hard (2-Turn Swap) | | | | | | |
| Q10 | Extreme (4-Domain) | | | | | | |

## Key Failure Patterns Observed
- (Bullet list of exact PostgreSQL / semantic traps triggered and at which complexity tier the model broke.)

## Raw Generated SQL & Execution Traces (Q1–Q10)
(Include exact SQL emitted and Postgres error or row sample per question.)
```
