# People Assistance — Phase 1 Agentic SQL Guide

**Goal:** a working, tiny Python SQL-assistant application connected to a completely new local Supabase project. It answers questions about fictional assistance records using PostgreSQL, not assumptions.

## 1. Scope and architecture

Use the principles in AGENTIC_SQL_MASTERY_PLAN.md §2–§5: wide views, precise metrics, structured analytics_query, bounded execution, grounded answers. Use PETTY_CASH_ELEVATION_PLAN.md and the five screens only as domain/reference context (beneficiary, category, amount, status, history). Ignore HAV §1, §3.5, §6.3, migration/fleet, legacy services and existing project infrastructure. The future three-zone layout (KPIs, charts, unified records) is explicitly out of scope.

Phase 1 flow:

    Question → one LLM → analytics_query (Pydantic) → parameterized SQL → local Supabase → answer

The LLM is the SQL analyst. It chooses the view, columns, filters, time window, grouping, aggregations and ordering. Python is a thin validation/compilation/execution boundary, not a collection of predefined handlers matching user questions.

**Hard rules**

- Every answer involving data must be grounded in executed SQL. Clarification or a genuinely unsupported request is not an analytical answer.
- Exactly one tool: analytics_query. Normally 1 SQL statement per question; maximum 2, including identity lookup or one repair. Do not generate 25 tool steps, plan loops, routing stages, multiple agents or retry chains. Stop after the second attempt and report the actual error if unsuccessful.
- No raw unrestricted SQL from the model; it generates structured query parameters that compile to SQL. No hardcoded question-to-SQL routing, canned answers, client-side sums, or bespoke handler per test.
- One concise persistent system prompt: 2,000–5,000 tokens total, including the schema card and 20–50 distinct representative examples (start with 24). Count with the selected model's tokenizer. Keep the user turn/results separate from the system prompt. Never insert the full benchmark into the prompt.
- Use Pydantic for the tool's JSON schema, validated arguments and typed result. PostgreSQL performs counts, sums, ranks, differences, percentages and intervals.
- No UI, CI/CD, GitHub Actions, LangGraph, RAG, vector DB, cloud deployment, agent teams, write tools, auth dashboards or additional databases. No writes by the LLM.
- Synthetic-only. No real beneficiary/medical data, no risk scores or automated decisions about eligibility, intent or misuse. The Sheikh reviews facts personally.
- Separate local read-only SQL login restricted to the two views; base tables only accessible by authorized setup/seed role. Reject unrecognized identifiers, invalid field combinations and unbounded operations. Bound parameters, 3-second statement timeout, 200 returned rows maximum (+ one internal row to detect truncation). Use fixed search_path and qualified names. Report truncation explicitly. Do not expose secrets.

### Minimal technology

Python, Pydantic, psycopg, Faker (optional; curated fictional names also fine), one LLM API/client configurable via environment, FastAPI only if HTTP is needed (GET /health, POST /ask). Start with terminal CLI; no web interface. Supabase local CLI + its required Docker services, not a new custom deployment stack.

### Minimal files

    people-assistance/
      supabase/config.toml
      supabase/migrations/001_tables.sql
      supabase/migrations/002_views.sql
      scripts/seed_data.py
      app/schema.py           # Pydantic contract, allowlisted schema metadata
      app/analytics.py        # small compiler + single SQL runner
      app/agent.py            # model, tool loop and CLI
      app/system_prompt.md
      tests/golden_questions.json
      tests/golden_sql.sql
      tests/expected_results.json
      tests/test_analytics.py
      .env.example
      requirements.txt
      README.md

Optional app/main.py only when terminal flow works and HTTP is requested. Keep files cohesive; no framework abstraction layers. Do not create real credentials in repository. Use a distinct project_id and unoccupied local ports; confirm existing Supabase projects are untouched. Run CLI setup only against the new project. Never reset an existing project.

## 2. Database contract

All IDs UUID, references stable and UNIQUE, monetary values NUMERIC(14,2) in AED. All event timestamps TIMESTAMPTZ. Use checks, NOT NULL where required, FKs, simple indexes on (person_id, requested_at), (person_id, paid_at), (person_id, decided_at), (category, paid_at), refunds(purchase_id), and status as useful. Keep domain categories to cash, medical, work. A purchase is a request for assistance regardless of whether it's paid in cash or a service.

| Table | Required fields |
|---|---|
| people | id PK, reference unique (P001…), name_en, name_ar, occupation, registered_at (date), optional fictional notes; omit unnecessary sensitive fields |
| budgets | id PK, year, category, allocated_amount; UNIQUE(year,category) |
| purchases | id PK, reference unique, person_id FK, budget_id FK, category, subcategory, description, requested_amount, approved_amount, paid_amount, status, requested_at, decided_at, paid_at, decision_note, has_documents |
| refunds | id PK, purchase_id FK, amount, reason, refunded_at |

Status: pending, approved, partially_approved, rejected, paid, cancelled. One payment maximum per request in Phase 1; positive paid_amount implies paid_at and valid paid status. A paid partial approval is detected by approved_amount < requested_amount, not by current status alone. Keep 0 <= paid <= approved <= requested; positive request amount; pending/rejected/cancelled have no payments, pending has no decision. Approved and paid records require decision date; pay after decision, refund after payment. Never exceed paid_amount in cumulative refunds. Store category and budget's request-year/category consistently. Budget allocations generated for observed calendar years and categories; they are not actual policy. Do not sum allocation on a request-grain view.

### 2.1 Wide views

**v_exec_assistance — one row per purchase.** Fields:

    assistance_id, reference, person_id, person_reference, name_en, name_ar,
    category, subcategory, description, status, has_documents,
    requested_amount, approved_amount, paid_amount, refunded_amount, net_paid_amount,
    requested_date, decided_date, paid_date,
    request_month, request_year, approval_month, approval_year, paid_month, paid_year,
    is_granted, is_paid, as_of_date, days_since_request

Aggregate refunds before joining so no request is duplicated. Refund totals reflect refunds linked to given requests through the as_of cutoff. Do not mislabel them as refunds issued during that request's paid period. SQL view may additionally expose approved_unpaid_amount (valid approvals only).

**v_exec_people — one row per person (LEFT JOIN all people).** Fields:

    person_id, person_reference, name_en, name_ar, occupation, registered_at,
    total_requests, total_grants, total_paid_grants,
    total_requested_aed, total_approved_aed, total_paid_aed,
    total_refunded_aed, net_assistance_aed,
    cash_assistance_aed, medical_assistance_aed, work_assistance_aed,
    pending_requests, rejected_requests, requests_last_30_days,
    requests_last_12_months, assistance_last_12_months,
    assistance_previous_12_months, first_request_date, last_request_date,
    first_grant_date, last_grant_date, average_grant_amount, days_since_last_request

All lifetime amounts and counts are computed on SQL side; totals zero for verified existing people with no transactions; dates and undefined averages NULL. Category totals use gross paid amounts. first_grant_date/last_grant_date and average_grant_amount in this view mean paid grants. Do not group by display name; distinct person IDs and references must survive duplicate names.

### 2.2 Time and definitions

Capture a single server-owned as_of per turn. Use Dubai-local calendar dates, convert timestamps consistently. Implement a simple transaction-local app-specific as_of setting for view/test parity, with a safe current-clock default; no HAV functions. Exclude events after cutoff; if querying a historic snapshot before a request's later approval/payment, derive as-of status and amounts from event times (or explicitly restrict Phase 1 to dataset snapshot). For Phase 1 benchmark, freeze as_of = 2026-12-07 23:59:59 Asia/Dubai, and seed no later events. Five years = 2021-12-08 through 2026-12-07 inclusive (six calendar-year labels possible); first and last partial years are labeled.

| User wording | Canonical definition |
|---|---|
| "How many grants did he get?" | COUNT paid requests (positive paid_amount and paid_at) |
| "Approved grants" | Approved amount >0, valid status and decision date |
| "Requests" | All submitted purchases, including unsuccessful requests |
| "How much did he receive?" | SUM paid_amount (gross); refunds only deducted for explicitly net amounts |
| "This year/month" | Calendar year/month to as_of; paid metrics use paid_date, decisions decided_date, requests requested_date |
| "Last year/month" | Entire preceding calendar year/month |
| "This year vs last year" | Comparable YTD vs prior YTD by default; explicitly full prior year when requested |
| "This month vs last month" | MTD vs comparable prior MTD by default; label both windows |
| "Interval this year" | Average calendar days between consecutive paid grants **within** this year; SQL LAG; same-day gap 0; <2 events NULL |
| "Most beneficiary" | Greatest total paid AED for period; all tied leaders; most frequent means greatest count instead |
| "Approval rate" | Approved / (approved + rejected) among decided requests, exclude pending/cancelled |
| "More assistance" | Report changed paid amounts/counts and dates; no automatic need/eligibility/intent judgement |

Use half-open date ranges. For growth percent, old=0 → undefined, not infinity. Explicitly distinguish unknown beneficiary vs known person with zero grants. Avoid guessing name transliterations; search exact case-insensitive name/reference, clarify tied identities, carry selected person_id/reference from current session. A name lookup is a SQL call; it is not free. Known reference bypasses lookup; lookup + analytical query uses two calls. No additional SQL for clarification.

**Illustrative interval:** 15 Jan → 1 Mar → 1 Mar → 15 Jun → 15 Nov → 1 Dec 2026 gives gaps 45, 0, 106, 153, 16 days, average 64.0 days. The first record has no gap. These dates are pinned for synthetic fixture P001.

## 3. Structured analytics_query: Pydantic contract

Define one typed tool (not a tool per metric). Example shape, expressed as JSON; the coding agent should implement minimal Pydantic models with Literal/Enum fields, typed filter values, bounded lists and model validation. Allowlist view/column combinations based on schema metadata, not a huge prompt.

    QuerySpec:
      view: Literal["v_exec_assistance", "v_exec_people"]
      select: list[Column] = []
      filters: list[Filter] = []
      period: Period | None = None
      group_by: list[Column] = []
      metrics: list[Metric] = []
      derived: list[DerivedMetric] = []
      having: list[MetricFilter] = []
      order_by: list[Sort] = []
      limit: int = 50 (1..200)
      include_top_ties: bool = false
      gap_rows: bool = false
      fill_months: bool = false

    Filter: column, op (eq, ilike, in, gt, gte, lt, lte, is_null, not_null), value
    Period: column (requested_date, decided_date, paid_date), window (this_year, last_year, this_month, last_month, prior_ytd, prior_mtd, last_30_days, last_90_days, last_12_months, all_time, custom), start/end only for custom
    Metric: alias, op (count, count_distinct, sum, avg, min, max, avg_gap_days, min_gap_days, max_gap_days), column (optional for count), optional filters and period
    DerivedMetric: alias, op (difference, pct_change, ratio_pct), numerator/left metric alias, denominator/right metric alias
    MetricFilter: alias, op (eq, gt, gte, lt, lte), value
    Sort: field (column or selected metric alias), direction (asc/desc)

Only expose supported columns per view. Validate aggregate fields/types, alias uniqueness, group-by consistency, legal date columns, no arbitrary expressions, limit, gap/tie/fill modes. Pydantic model validation is not a SQL permission boundary by itself: the compiler must quote allowlisted identifiers (psycopg.sql.Identifier), use parameters for values, and enforce read-only role and timeout. Sort tie policy: include all co-leaders for top-1 with ties on metric; stable secondary person_id (or request ID) for exact top-N. No separate count query for truncation.

Generic compiler: select, filtered aggregates, GROUP BY, HAVING, ORDER BY, LIMIT. For two periods use one statement with conditional aggregates; compute derived metric arithmetic using SQL in a safe outer query. A small server-owned LAG composition handles gap metrics and gap rows (partition by person_id if multiple people). Gap inputs must first filter to the intended event population and period. SQL gap rows return first NULL. Monthly zero-fill uses a tiny SQL-generated/calendar-values spine with the selected dates; no extra DB calls. The narrow operations are bounded reusable SQL constructs, never question-specific handlers. If an operation cannot be expressed safely, fail clearly and extend only when a real benchmark gap warrants it.

Example:
    {"view":"v_exec_assistance","filters":[{"column":"person_reference","op":"eq","value":"P001"},{"column":"is_paid","op":"eq","value":true}],"period":{"column":"paid_date","window":"this_year"},"metrics":[{"alias":"grant_count","op":"count"},{"alias":"avg_interval_days","op":"avg_gap_days","column":"paid_date"}]}

The intended SQL shape (simplified; compiler binds reference and date bounds):

    WITH events AS (
      SELECT assistance_id, paid_date,
             paid_date - LAG(paid_date) OVER (ORDER BY paid_date, assistance_id) AS gap_days
      FROM public.v_exec_assistance
      WHERE person_reference = %s AND is_paid
        AND paid_date >= %s AND paid_date < %s
    )
    SELECT COUNT(*) AS grant_count, AVG(gap_days) AS avg_interval_days FROM events;

Return rows, columns, rows_truncated, SQL call count, elapsed_ms; log compiled SQL and parameters locally for testing (never production PII). Single aggregate over an empty filtered set returns 0 for count, COALESCE(sum,0), NULL for undefined averages. No second query just to fetch metadata or totals.

### 3.1 Tool loop

1. Receive user text and optional conversation reference. LLM generates QuerySpec.
2. Validate; compile; execute SQL once. Count failed execution attempts too; validation failures can trigger at most one bounded model correction. Never start a new multi-step loop.
3. Return verified result to LLM for a concise answer, or allow one additional query only for identity resolution or repair/completion. Enforce the cap server-side, not via prompt alone.
4. Stop. Empty/ambiguous results are explicit; no guessed numbers, statuses or medical conclusions. Preserve resolved identity and metric/period for immediate follow-ups.

Default answer shows actual number, requested period and metric semantics. Example after seeding fixed fixture P001: "Ahmed Al Mansoori received 9 paid grants in the recorded history." A no-match answer asks for reference; duplicate name asks which person. For broad history, expose rows and show truncation.

## 4. System prompt design — 2–5k tokens

Use 1 system message containing role, rules, exact tool schema card, view grain/columns, metric/date glossary, and **24 compact few-shot examples**. Count the complete rendered prompt (including schema card); 2,000–5,000 tokens max; aim ~3,000. Tool's JSON schema is supplied via Pydantic; do not repeat its entire JSON schema in prose if already transmitted. Keep model/tool payload measured and avoid injecting all 100 golden questions. Use examples of query reasoning/structured arguments, no hardcoded answer values or copy-pasted benchmark IDs.

Suggested system text:
"You are a PostgreSQL analytics engineer for People Assistance. Convert user questions in English/Arabic into a validated analytics_query call. You have two views with different grains. Use the metric definitions and Dubai periods. The database is authoritative. Select the simplest valid shape; maximum 2 executions, normally 1. Never infer eligibility, abuse or intent. If unsure of a person's identity, query candidates and ask for a reference when ambiguous. Paid vs approved are different; request timelines use request dates, approved timelines decision dates, payments paid dates. Use the provided structured schema; do not invent columns or syntax. Return short factual answers supported by SQL rows, with period and AED where relevant. Do not invent results."

### 4.1 Twenty-four examples to encode in the prompt

Use compact **actual QuerySpec JSON** (fill all needed properties following the schema) generated once by the coding agent from this matrix and validated with Pydantic. These examples demonstrate distinct primitives and use different fictional references/thresholds/periods from the frozen golden questions. P and A are shorthand here for v_exec_people and v_exec_assistance; the actual examples must use full view names. Example rows are not answers and are not benchmark queries stored as handlers.

| # | Example user wording | Intended query shape / SQL primitive |
|---|---|---|
| E01 | How often has P017 been paid ever? | P select total_paid_grants, person_reference eq P017 |
| E02 | Find the beneficiary called Mariam Test. | P select person_reference, names; name ilike exact; multiple → clarify |
| E03 | What has P021 been promised in total? | P select total_approved_aed |
| E04 | How much did P019 actually receive in Q2 2025? | A paid filter, paid_date custom range, SUM(paid_amount) |
| E05 | List P046's three latest applications. | A person filter, select request details, requested_date DESC, limit 3 |
| E06 | How many applications were made in February 2024? | A COUNT, requested_date custom |
| E07 | Who received the largest amount in Q3 2025? | A paid filter, group person_id/reference, SUM, DESC top 1 WITH TIES |
| E08 | Rank the 3 people by approvals in 2024. | A granted filter, decided_date in year, group person, COUNT DESC limit 3 |
| E09 | Show paid grant totals by category during Q4 2024. | A paid filter, paid_date range, GROUP BY category, SUM |
| E10 | Count different people supported at work in March 2025. | A paid + work, paid_date range, COUNT DISTINCT person_id |
| E11 | Which categories had above AED 150,000 paid in 2025? | A group category, SUM, HAVING sum > 150000 |
| E12 | Give monthly paid amounts for all of 2024. | A paid_date range, paid_month grouping, SUM and fill_months |
| E13 | How much treatment assistance did P027 receive over the past 90 days? | A paid + medical, person filter, paid_date last_90_days, SUM |
| E14 | What's the remaining approved amount of open P016 grants? | A granted + person, SUM(approved_unpaid_amount) |
| E15 | How many requests did we approve or reject in July 2025? | A decided_date custom, two filtered COUNT metrics |
| E16 | How many rejected applications did P029 make in 2024? | A rejected filter, decision/request date clarify wording; explicitly use request date for "made" |
| E17 | Compare requested AED in 2023 and 2024 for P031. | A two SUM metrics with requested_date periods, difference, pct_change |
| E18 | What percent of March 2024 paid amounts went to work support? | A total SUM and filtered work SUM, ratio_pct |
| E19 | Average spacing between P036's paid grants over the last 90 days? | A paid + person + period; avg_gap_days(paid_date) |
| E20 | List day gaps between P042's medical payments in 2025. | A paid + medical + person, paid date range, gap_rows |
| E21 | Which people averaged under 21 days between grants in 2024? | A paid, group person, count >=2 and avg_gap_days <21 HAVING |
| E22 | What did P044 receive after refunds from 2024 grants? | A paid, paid_date 2024, SUM(net_paid_amount) |
| E23 | كم مبلغ المساعدات الطبية في أبريل ٢٠٢٥؟ | A paid + medical, paid_date custom April 2025, SUM |
| E24 | And in 2024 instead? (after E13) | Carry P027 + same medical paid metric, replace period with 2024 |

Illustrative actual JSON example (E19):

    {"view":"v_exec_assistance","filters":[{"column":"person_reference","op":"eq","value":"P036"},{"column":"is_paid","op":"eq","value":true}],"period":{"column":"paid_date","window":"last_90_days"},"metrics":[{"alias":"interval_days","op":"avg_gap_days","column":"paid_date"}]}

The coding agent must create/test all 24 concrete example arguments and optionally expand up to 50 only if the token cap allows and the examples provide a genuinely new pattern. The example matrix is a guide; not the final token-counted system prompt. No need to build multiple prompt classes or automated prompt optimizers.

## 5. Synthetic data — first task

Use the separate SYNTHETIC_DATA_AGENT_PROMPT.md. Produce two schema migration files, a deterministic Python seeder, fixture summary and integrity checks. Never use real records from the reference screenshots. Target 80 people and 1,000–2,000 requests over five years, with deliberately varied trajectories: occasional, periodic, recurring, emergency, increasing requests, people who stop requesting, partially approved, refunds, duplicates and zero paid grants. Include fixed P001–P006 fixtures and unique references so the benchmark is meaningful.

Budget and category selection must not turn medical hardship or frequent requests into an abuse label. Actual findings are factual: recent dates, intervals, cumulative support, request/payment ratios, changes.

## 6. Acceptance & implementation order

1. **Data only:** Create isolated Supabase, tables, deterministic seed, wide views. Verify row counts, amount conservation, referential integrity, date/category distributions, fixture cases.
2. **SQL engine:** Create one Pydantic spec, generic compiler and read-only runner. Test against SQL directly; implement only operations needed for benchmark. Verify no extra SQL for answering a normal question.
3. **Agent:** Build system prompt & 24 examples; one LLM with one tool and 2-call cap. Begin with CLI; test 6 critical questions: lifetime grants, yearly interval, top beneficiary this year/month/last year/last month.
4. **Benchmark:** Use the appended 100 questions. Write independent golden SQL and expected JSON from seeded base data before tuning. Run locally, uncached, with fixed as_of. Verify 100/100 (including precise clarification/null/zero behavior), then 20+ withheld paraphrases. Track correctness, SQL call count and latency; no arbitrary latency target for the LLM, but do report p50/p95. Any failure must be attributed to semantics/compiler/model, not masked by an invented answer.
5. Stop. No UI, CI/CD, reporting or additional features until the user requests the next phase.

At completion provide real seed statistics and actual benchmark output, with run commands. Do not claim that data or tests are working if they have not been run against local Supabase.

---

# Appendix — Frozen 100 golden questions

## Fixture and oracle instructions

- Generate 80 fictional beneficiaries using a fixed seed (e.g. 42); use stable person references P001–P080. In the benchmark, [P001] means substitute the seeded fictional display name **and** its reference if necessary. First question uses the pinned fictional fixture Ahmed Al Mansoori (P001). All “he/his” tests use the specified conversation context.
- Ensure P001 has multiple paid grants this year, including same-day or irregular gaps, at least one prior-year grant, and different categories. P002 has exactly one paid grant this year; P003 has no paid grants this year but has past history. P004 has requests but no lifetime paid grants. P005 and P006 share a display name but have different references. Include pending, rejected, partial approvals, refunds (including multiple refunds against one request), boundary timestamps, ties, empty periods, and both English and Arabic names. Preserve 50–100 people with variable frequency across five years.
- Before changing prompts, freeze this list, fixture seed, as_of and exactly 100 manually reviewed direct PostgreSQL oracle queries (or expected clarification for ambiguity cases). The test runner computes expected values independently of analytics_query, preferably against the four base tables. Store canonical expected results as JSON, including ordered rows, currency values, dates, and nulls. Do not generate expected values from the agent under test.
- Each table row specifies the intent/oracle operation. P = v_exec_people; A = v_exec_assistance. Use P for lookup/rollup, A for period filtering as needed. Actual values and executable oracle SQL are to be generated and verified after the synthetic database exists.
- Run every question uncached; preserve conversation state only for explicitly marked follow-ups. Validate exact counts, values, identity, period, chronology and top-N order, not text similarity. Record question ID, structured call, compiled SQL, SQL-call count, latency, result/expected result and pass/fail. Run all 100 locally, target 100/100 for this frozen suite before adding UI. No scoring credit for correct answers fabricated without SQL; clarification-only cases can use zero calls.

## A. Individual lifetime history (Q001–Q010)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q001 | How many grants did Ahmed Al Mansoori (P001) get till now? | P: total_paid_grants |
| Q002 | How many assistance requests has [P001] submitted in total? | P: total_requests |
| Q003 | How many grants were approved for [P001]? | P: total_grants |
| Q004 | How much money has [P001] received since registration? | P: total_paid_aed |
| Q005 | What is the total amount [P001] requested? | P: total_requested_aed |
| Q006 | How much was approved for [P001] overall? | P: total_approved_aed |
| Q007 | When did [P001] receive the first grant? | A: MIN(paid_date), paid only |
| Q008 | When did [P001] receive the last grant? | A: MAX(paid_date), paid only |
| Q009 | What was [P001]'s largest paid grant? | A: max paid amount, all ties with dates |
| Q010 | Show [P001]'s entire assistance history. | A: request reference, dates, category, status, requested, approved, paid, refunds; newest first |

## B. Grant frequency and intervals (Q011–Q020)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q011 | What is [P001]'s average interval between grants this year? | A: average paid-event gap, YTD |
| Q012 | What was [P001]'s interval between grants last year? | A: average paid-event gap, full prior year |
| Q013 | How many days since [P001]'s last grant? | A: as_of date minus MAX paid_date |
| Q014 | What is [P001]'s shortest gap between grants this year? | A: minimum paid-event gap, YTD |
| Q015 | What is [P001]'s longest gap between grants this year? | A: maximum paid-event gap, YTD |
| Q016 | Show the dates and gaps between each of [P001]'s grants this year. | A: ordered paid dates and LAG day differences; first NULL |
| Q017 | How often did [P001] request assistance this year? | A: count requests and average request-event gap, YTD |
| Q018 | Is [P001] receiving grants more frequently this year than during the same period last year? | A: paired YTD/prior YTD count and mean gap; state both metrics |
| Q019 | What is [P002]'s grant interval this year? | A: one event, interval NULL |
| Q020 | What is [P003]'s grant interval this year? | A: zero events, interval NULL |

## C. Individual period queries (Q021–Q030)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q021 | How many grants did [P001] receive this year? | A: paid count YTD |
| Q022 | How many did [P001] receive last year? | A: paid count full prior year |
| Q023 | How many grants did [P001] get this month? | A: paid count MTD |
| Q024 | How many grants did [P001] get last month? | A: paid count prior calendar month |
| Q025 | How much did [P001] receive this year? | A: paid sum YTD |
| Q026 | How much did [P001] receive last year? | A: paid sum full prior year |
| Q027 | How much did [P001] receive this month? | A: paid sum MTD |
| Q028 | How much did [P001] receive last month? | A: paid sum prior calendar month |
| Q029 | How many times did [P001] ask for help in the last 30 days? | A: request count rolling 30 days |
| Q030 | How much assistance has [P001] received in the last 12 months? | A: paid sum rolling 12 months |

## D. Top beneficiaries and rankings (Q031–Q040)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q031 | Who is the top beneficiary this year? | A: group person_id, paid sum YTD, greatest including ties |
| Q032 | Who benefited the most this month? | A: top paid sum MTD |
| Q033 | Who received the most assistance last year? | A: top paid sum prior calendar year |
| Q034 | Who was the top beneficiary last month? | A: top paid sum prior calendar month |
| Q035 | Show the top 10 beneficiaries of all time by amount received. | P: sort total_paid_aed descending, positive only |
| Q036 | Who received the most grants this year? | A: max grouped paid count YTD |
| Q037 | Who requested assistance most often this month? | A: max grouped request count MTD |
| Q038 | Who received the largest single grant last year? | A: top individual paid_amount prior year |
| Q039 | Show the top five recipients of medical assistance this year. | A: medical paid sum per person YTD, top 5 |
| Q040 | Which five people received the most work-related assistance last year? | A: work paid sum per person prior year, top 5 |

## E. Overall totals and trends (Q041–Q050)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q041 | How much assistance did the Sheikh give this year? | A: paid sum YTD |
| Q042 | How much assistance was given last year? | A: paid sum prior year |
| Q043 | How much have we given this month? | A: paid sum MTD |
| Q044 | How much was paid last month? | A: paid sum prior month |
| Q045 | How many distinct people received assistance this year? | A: COUNT DISTINCT person_id among paid events YTD |
| Q046 | How many people received help last year? | A: distinct paid recipients prior year |
| Q047 | How many grants did we pay this year? | A: paid count YTD |
| Q048 | Show total assistance paid for each year in the five-year dataset. | A: group paid_year, paid sums; label partial years |
| Q049 | Show monthly amounts paid this year, including months with no grants. | A: month grouping; deterministic January–as_of month zero-fill |
| Q050 | How much assistance has been paid in total over the dataset? | A: lifetime paid sum |

## F. Categories and purposes (Q051–Q060)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q051 | How much cash assistance did [P001] receive this year? | A: cash paid sum YTD |
| Q052 | How many medical grants did [P001] receive in total? | A: medical paid count lifetime |
| Q053 | How much work-related assistance has [P001] received? | A: work paid sum lifetime |
| Q054 | Break down [P001]'s assistance by category. | A: group category, paid count and sum |
| Q055 | Which category accounted for the most assistance this year? | A: group category, top paid sum YTD |
| Q056 | How much did the Sheikh provide for medical assistance last year? | A: medical paid sum prior year |
| Q057 | How many people received work support this year? | A: work distinct paid recipients YTD |
| Q058 | What were the most common reasons for medical assistance this year? | A: medical request count by subcategory YTD, descending |
| Q059 | Show all grants for equipment support last year. | A: work/equipment paid records prior year |
| Q060 | How much of this year's assistance was direct cash, as a percentage? | A: 100 * cash gross paid / total gross paid YTD; NULL if denominator zero |

## G. Status, approvals and outstanding amounts (Q061–Q070)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q061 | How many requests are currently pending? | A: pending count as_of |
| Q062 | What is the total amount requested in pending applications? | A: pending requested sum as_of |
| Q063 | Does [P001] have any pending requests? | A: pending rows/count for person |
| Q064 | How many of [P001]'s requests were rejected? | P: rejected_requests |
| Q065 | How many requests were rejected this year? | A: rejected, decided_date YTD |
| Q066 | How much was approved but remains unpaid? | A: sum approved_amount - paid_amount for valid approvals |
| Q067 | Which grants were approved this month? | A: is_granted, decided_date MTD, even if paid later |
| Q068 | How many requests were partially approved last year? | A: valid approval with 0 < approved < requested, decided_date prior year, including paid status |
| Q069 | What is the approval rate for decided requests this year? | A: approved count / (approved + rejected) using decision date YTD; exclude pending/cancelled |
| Q070 | Which pending requests have been waiting more than 30 days? | A: pending, request age strictly >30 calendar days |

## H. Comparisons and changes (Q071–Q080)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q071 | Compare what [P001] received this year and the same period last year. | A: paired YTD/prior YTD gross paid, difference and pct change |
| Q072 | Is [P001] asking for more money than during the same period last year? | A: paired request sums, difference and pct change |
| Q073 | Compare total assistance this month with last month. | A: full MTD vs equal elapsed prior-month period; label both |
| Q074 | How does this year's total assistance compare with the entire previous year? | A: YTD vs explicit full prior year sums, difference, pct |
| Q075 | Which beneficiaries received more grants than during the same period last year? | A: paired paid counts grouped by person, current > prior |
| Q076 | Who had the biggest increase in requested amounts this year versus the same period last year? | A: per-person paired requested sums, greatest positive absolute increase |
| Q077 | How many more people received assistance this year than by the same date last year? | A: paired distinct recipient counts, difference |
| Q078 | Compare medical assistance paid this year with the same period last year. | A: medical paired paid sums, difference and pct |
| Q079 | Which month this year had the highest total assistance? | A: grouped paid_month sums, max including ties |
| Q080 | Show [P001]'s yearly paid-grant count and total amount received. | A: group paid_year, paid count and gross sum; label partial years |

## I. Review signals, refunds and reconciliation (Q081–Q090)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q081 | Who received more than 10 grants this year? | A: group person, paid count YTD >10 |
| Q082 | Who submitted at least 3 requests in the last 30 days? | A: group person, request count rolling 30 days >=3 |
| Q083 | Who had at least 2 paid grants this year with an average gap under 14 days? | A: grouped paid gap stats YTD, count >=2 and mean gap <14 |
| Q084 | Which requests from this year lack supporting documents? | A: requested_date YTD, has_documents=false; NULL only if explicitly missing |
| Q085 | Show [P001]'s requests over AED 20,000 this year. | A: requested_amount >20000, request date YTD |
| Q086 | Which beneficiaries received a grant within 7 days of their previous grant this year? | A: grouped LAG over paid events YTD, any gap <=7; show dates/gap, no abuse conclusion |
| Q087 | How much of [P001]'s received assistance has been refunded? | P: total_refunded_aed |
| Q088 | What is [P001]'s net assistance after refunds? | P: total_paid_aed minus total_refunded_aed |
| Q089 | Who returned part or all of their assistance? | P: total_refunded_aed >0; person reference, gross/refund/net |
| Q090 | Show gross, refunded and net amounts for medical grants paid this year. | A: medical paid YTD, sums of paid, refunds associated as_of, net |

## J. Follow-ups, bilingual queries and edge cases (Q091–Q100)

| ID | Golden question | Expected SQL intent |
|---|---|---|
| Q091 | And how many did he get last year? | Context Q001 with P001 resolved; A: paid count prior year |
| Q092 | What about this year only? | Context Q004 (P001 gross paid); A: gross paid sum YTD |
| Q093 | What was his interval this year? | Context Q001; A: paid gaps YTD for P001 |
| Q094 | And for medical only? | Context Q093; A: P001 medical paid gaps YTD |
| Q095 | كم منحة استلم [P001] حتى الآن؟ | P: count paid grants lifetime, answer Arabic |
| Q096 | من أكثر شخص حصل على مساعدات هذا الشهر؟ | A: top paid sum MTD, Arabic answer |
| Q097 | كم يوماً بين منح [P001] هذا العام في المتوسط؟ | A: average paid gap YTD, Arabic answer |
| Q098 | How many grants did [shared display name of P005/P006] get? | P: identity matches both; ask for reference/clarification, no merged count |
| Q099 | How many grants has [P004] received? | P: verified existing person, zero paid grants, not unknown person |
| Q100 | How much assistance did we give in January 2030? | A: future period vs as_of; zero recorded paid amount, explicitly future; no forecast |

## Implementation acceptance

1. Freeze benchmark and independent reference SQL/expected JSON before tuning LLM prompts.
2. Test fixture invariants (one row per view grain, unique IDs, duplicate names, event chronology, refund reconciliation, explicit as_of).
3. Test query compiler allowlists, parameter binding, role privileges, result caps and timeouts separately from these 100 natural-language questions.
4. Run mandatory Q001, Q011, Q031–Q034 first, then all 100; check results against oracle, not the agent's explanation. Preserve failing cases and fix semantic definitions/compiler before expanding scope.
5. Keep 20+ withheld paraphrases for a later independent generalization check; do not train prompts on the whole benchmark.
6. No real-data deployment without access controls, privacy review and a human review workflow. This phase is synthetic and local only.

