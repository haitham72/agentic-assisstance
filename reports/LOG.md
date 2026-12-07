# Change log

One entry per fix: what failed, what changed, which option (prompt example / generalise primitive / new primitive).

## 2026-12-07 iteration 1: prompt fixes (rung 1: prompt example/rule)
Failures seen in the first matrix (qwen3.5-4b and 9b, thinking off/on): Q031-Q034 ranked all time because the model omitted `period`; the 9B mapped "this year" to calendar_year 2025 (Q011); "How much did Ahmed receive this year?" picked net_paid_aed instead of paid_aed.
Changes (all in app/prompt.py, nothing else):
1. Added "Today is 2026-12-07 (as_of). Never compute dates" (rendered from AS_OF).
2. Period is mandatory whenever the question has any time wording; this/last year and month, today, yesterday always use `preset`. Removed "(or omit period)".
3. Ranking rule now includes the period; added two ranking examples with preset this_year / last_month and one "given ... this month" example.
4. Added a vocabulary line: receive/got/given/paid = paid_aed or paid_count (gross); only "net"/"after refunds" = net_paid_aed; grants = paid_count.
Prompt size stays under the 3.5k-token cap (about 1.96k tokens).
Deferred: thinking-on runs. The 9B averaged 87 s per question with thinking on (3 of 8 timed out at 120 s), too slow for a voice app, so matrices run with thinking [false] only for now.
Follow-up on iteration 1 (still rung 1): after the rules above, all four ranking questions STILL came back without `period` (and the first reply even without `metrics`, so one repair ran). Cause: the examples listed keys as metrics, group_by, order, include_top_ties, period, so the model copied that key order and stopped before the optional `period`. Fix: examples are now rendered in schema key order (mode, person, metrics, period, filters, group_by, order, limit, include_top_ties) via `_ordered()` in app/prompt.py. Direct probes then returned period for "top beneficiary this year" and "most assistance last year".
Further prompt tries for qwen3.5-9b on "Who received the most assistance last year?" (a "final check" line, a "last year" phrase mapping, ranking examples worded "most assistance / most help"): the 9B still dropped `period` there, and the 4B regressed on Q032 and Q034 (6/8). Measured best prompt is the one before those extra tweaks (4B 8/8, 9B 7/8), so I reverted them. Still rung 1. If the 9B keeps failing Q033, the next option is rung 2 (make `period` required in the schema).

## 2026-12-07 G1 iteration 2

### 1. Make `period` required (rung 2: generalize the schema)
Failed: with an optional `period`, constrained decoding let the 9B drop it on Q033 ("Who received the most assistance last year?" ranked all time).
Changed: `QuerySpec.period` has no default (all_time must be written out explicitly); examples and tests updated. Result: 20q matrix first went DOWN (4B 11/20, 9B 7/20) because the models then dropped `metrics` instead (optional-key fragility moved). So `metrics` is now required too ([] only for list mode). Then 9B dropped `person` (a confident wrong number on Q011/Q019/Q020: population-wide average gap), so `person` is required and nullable (null = everyone). Every key that decides the meaning of the query is now required.
Matrix 20q (thinking off): 4B 15/20, 9B 13/20. Q033 now passes on both. Remaining failures are the 5 inexpressible questions (Q016 Q060 Q069 Q071 Q083), plus 9B Q049 (wrong_rows) and Q095 (Arabic count read as paid_aed).

### 2. Arabic vocabulary line (rung 1: prompt)
Failed: 9B answered Q095 "كم منحة استلم ..." with paid_aed (an amount) instead of paid_count.
Changed: one line in the vocabulary rule: "كم منحة" / "عدد المنح" = paid_count; "كم مبلغ" / "كم استلم من المال" = paid_aed.
Matrix 20q: 4B 15/20, 9B 14/20 (Q095 fixed on the 9B, nothing regressed).

### 2b. Ties only for single-winner questions (rung 1: prompt)
Failed: 9B Q049 ("monthly amounts this year") added `order: desc` + `include_top_ties: true`, which collapses the monthly breakdown to ONE row: a confident wrong answer.
Changed: ranking rule now says ties/order only for "who/which ... most/top" questions, never for month/year/category breakdowns.
Failed (found while re-running 2b): 9B Q049 still wrong: it sent `order: "asc"` meaning "ascending months", but `order` sorts by the first metric VALUE, so the months came out sorted by amount.
Changed (rung 1): prompt says `order` sorts by the first metric value, not by date; months/years come out in date order, so breakdowns leave `order` out (order only for highest/lowest); added a "monthly totals" example without order/ties.
Matrix 20q: 4B 15/20, 9B 15/20. Only the 5 inexpressible questions fail (Q016 Q060 Q069 Q071 Q083), on both models.

### 3. Honest escape hatch (rung 2 schema + rung 1 prompt)
Failed: for the 5 inexpressible questions (Q016 Q060 Q069 Q071 Q083) both models silently answered the nearest expressible query: 5 confident wrong numbers each.
Changed: `mode: "unsupported"` + `reason` (agent returns status `unsupported`, no person lookup, no SQL). Prompt rule: use it when the fields cannot express the question; four unsupported examples (percentage, two-period comparison, threshold on totals, day-gap list; none uses golden wording). Bench: per-combo `wrong_numbers` (reasons wrong_value + wrong_rows) in progress, per-combo reports and the matrix file, separate from unsupported/clarify/timeout.
Matrix 20q: 4B 15/20 with 2 wrong numbers, 9B 15/20 with 2 wrong numbers (was 5 and 5). Prompt is now about 2.5k tokens. These unsupported examples get removed as each primitive in step 4 lands.

### 4a. `compare_to` (rung 3: new primitive, general)
Failed: Q071 (compare this year with the same period last year) was answered with a single-period number (wrong value).
Changed: `compare_to: previous_period | same_period_last_year` (dates.comparison_window; this_year vs the comparable year-to-date last year, month-to-date vs the equal part of the prior month, etc.). Per metric the compiler returns `<m>`, `<m>_previous`, `<m>_difference`, `<m>_pct_change` (NULL when previous = 0), also with group_by person/category. Rejected in the schema: all_time period, gap metrics, pending metrics (snapshots), month/year grouping, list mode. Prompt: one rule + one example replaces the "comparing two periods" unsupported example.
Tests: Q071 against the oracle, NULL pct, grouped compare, bad specs, comparison windows.
Matrix 20q: 4B 16/20 (1 wrong number), 9B 16/20 (3 wrong numbers). Q071 passes on both.

### 4b. `show_share` + `contains_row` comparator (rung 3: new primitive)
Failed: Q060 (cash share of this year's assistance, percent): both models returned the cash amount, not a percentage (wrong value).
Changed: `show_share: true` on grouped aggregates adds `pct_of_total` (first metric's share of the sum over all returned groups, SUM() OVER () in SQL, rounded to 2). Schema: needs aggregate + group_by, a count/sum first metric, no compare_to. compare.py gets `contains_row`; Q060's oracle and expected are now `contains_row [["cash", 27.01]]`. Prompt: show_share rule + category-share example replaces the percentage "unsupported" example.
Matrix 20q: 4B 16/20, 9B 17/20 (9B passes Q060; 4B passes it in one run and returns wrong rows in another: temperature 0 but the prompt differs per run only through the context, so this is run-to-run server variance).
(bench bug fixed on the way: expected_summary crashed on the new kind.)

### 4c. `approval_rate_pct` metric (rung 3)
Failed: Q069 (approval rate this year): models answered approved_count or request_count (a count, not a rate).
Changed: named metric approval_rate_pct = 100 * approved / (approved + rejected) by decided_date, NULL if the denominator is 0 (new metric kind ratio_pct; pending and cancelled excluded).
Matrix 20q after 4c: 4B 18/20 (1 wrong number), 9B 17-18/20; Q069 passes on both.

### 4d. `having` (rung 3) + generator fixture
Failed: Q083 (at least 2 paid grants this year with an average gap under 14 days) had an EMPTY expected result, so it could not test anything, and the models ignored the threshold.
Changed: (data) generator fixture GAP_FIXTURE: P007 (bulk person, no other 2026 grants) gets 3 paid grants on 2026-10-05, 10-12, 10-22 (gaps 7 and 10, average 8.5), added after the refund draw so no other generated row changes. (primitive) `having: [{metric, op: gt|gte|lt|lte|eq, value}]`, only with aggregate + group_by, compiled to SQL HAVING (the metric may be one not selected; gap metrics build the gap CTE; NULL never passes). Prompt: one rule + one example replacing the threshold "unsupported" example.
Expected values changed by the new fixture: Q049 2026-10 69450 -> 75450 (+6000); Q060 cash share 27.01 -> 27.36; Q069 85.71 -> 85.87 (3 more approved decisions this year); Q083 [] -> [["P007", 3, 8.5]]. Q031-Q034 unchanged.
Matrix 20q: 4B 17/20 (2 wrong numbers), 9B 18/20 (2 wrong numbers). Q083 and Q069 pass on both. Note: run-to-run variance at temperature 0 (Q020, Q025, Q060 flip between runs on the same prompt): LM Studio is not bit-deterministic.

### 4e. `mode: "gaps"` (rung 3)
Failed: Q016 (dates and gaps between P001's grants this year): both models returned a monthly count (wrong rows) or said unsupported.
Changed: `mode: "gaps"` (person required, metrics []): the person's paid dates in the period with days since the previous paid grant (first is NULL); honours filters (gaps between medical grants only). Prompt: one mode description + one example replaces the last "unsupported" example (the unsupported hatch keeps the forecast example).
Matrix 20q: 4B 19/20 (1 wrong number), 9B 18/20 (2 wrong numbers). Q016 passes on both. The remaining misses are run-to-run flips (9B Q019/Q020, 4B Q025), not systematic.
Prompt size: about 2.75k tokens (cap 3.5k).

### 5. Golden part 3: expected set raised to 50 (no new primitives)
Added oracle SQL (base tables only) and expected values for 30 more questions across sections A-J, incl. 3 follow-ups (Q091 after Q001, Q092 after Q004, Q094 after Q093 after Q001) and 2 Arabic (Q096, Q097). Matrix 50q (thinking off, `reports/2026-12-07_2005_matrix_50q.md`): 4B 40/50 (10 wrong numbers, avg 611 ms), 9B 43/50 (7 wrong numbers, avg 1885 ms).
Failure groups (no primitive added in this pass):
- No date-valued metric: Q007/Q008 (first/last grant date) answered with a monthly count, both models: wrong_value. Needs a primitive (min/max of a date column) or `unsupported`.
- "the Sheikh" taken as a person name (Q041, both): person rule / vocabulary (rung 1).
- Metric order: Q054 breakdown returned [amount, count] where the oracle row is [count, amount]; the comparator is order-sensitive on values (harness choice, not a wrong number).
- Follow-up with a changed shape: Q094 ("And for medical only?" after gaps) re-ran max_gap_days instead of mode gaps; Q091 4B only.
- Run-to-run flips: Q019/Q020 (9B), Q025 (4B), Q038/Q079/Q080 (4B).

## 2026-12-07 queue item 0: quick fixes
- a. Oracle bug (data/oracle, not a model fault): Q093 "What was his interval this year?" is an average: expected 64.0 added; Q094 "And for medical only?" is the medical average gap: expected 259.0, kind value (was rows). Expected set is now 51.
- b. Comparator (harness): within a row values match as a multiset for value / rows / contains_row; row order still matters.
- c. Prompt rule (rung 1): "the Sheikh", "we", "us", "the office", "the organisation" mean person null (Q041 passes on both models now).
- d. Date-valued metrics (rung 3): `first_paid_date`, `last_paid_date` (MIN/MAX of paid_date, NULL if none; not allowed with compare_to), template answer prints the ISO date. Q007/Q008 pass on both models.
- e. Determinism: `seed: 42` is now sent on every chat completion. Sequential probes (same prompt 5x, six prompts interleaved 4x, 4B and 9B, with and without seed) were already identical, so the earlier flips were NOT model nondeterminism at temperature 0; they coincided with overlapping matrix runs on the same LM Studio. With seed 42 and runs strictly one at a time, two consecutive 51-question matrices were IDENTICAL on both models, question by question.
Matrix 51q twice (thinking off): 4B 45/51 (6 wrong numbers, avg 814 / 909 ms), 9B 47/51 (4 wrong numbers, avg 2446 / 2433 ms).
Remaining failures (identical in both runs). 4B: Q038 (largest single grant last year: wrong rows), Q054 (breakdown: returns amount only, no count), Q060, Q079, Q080, Q091. 9B: Q020, Q048, Q054, Q093. All are wrong numbers (none are escapes), i.e. model/prompt issues for the next iteration.
Rule from now on: a gate pass means two consecutive identical runs, one run at a time.

## Phase 2a: data = screens (item A)
Reshaped per START_HERE Phase 2a: category work -> office (generator, budgets, CHECKs, views, prompt: "office help", "work support" = office); statuses pending, on_hold, approved, paid, rejected, cancelled (partially_approved dropped; derived flag `is_partial`, `partial_approval_count` uses it; ~5% of undecided bulk requests become on_hold via a separate RNG, so no other draw moved); people get gender (male/female, from first name), nationality (UAE 55%, Egypt, Pakistan, India, Yemen, Jordan, Sudan, Philippines), fake emirates_id 784-YYYY-NNNNNNN-C (YYYY a plausible birth year 1960-2003, check digit), photo_url NULL; requests get reference AssistanceReq/YYYY/MM/NNNN (global sequence in requested_at order), created_by (4 officers), decided_by (only when decided), payment_voucher PV/YYYYMM/NNN (only when paid); `attachments` table created, empty. Views expose gender, nationality, is_partial, created_by, decided_by, payment_voucher; v_exec_people exposes gender, nationality, emirates_id, photo_url, on_hold_requests, office_assistance_aed. QuerySpec: filters gain nationality and gender (stored and filterable for questions, never part of a score); `person` accepts {"emirates_id": ...} (looked up in Python, masked 784-****-*****-C in answers, never in candidates); metric on_hold_count added.
Expected values changed: Q054 category row "work" -> "office"; Q061 pending now 197 -> 190 (7 requests became on_hold); Q062 pending requested AED 1,005,910 -> 973,620. Every other expected value is unchanged (P001: 9 paid, 47,000, 750 refunded, gaps [45,0,106,153,16] still hold). Tests that pinned PRQ-... references moved to the new format.

## Evidence + block (item B)
Every AskResult now has `evidence` (request records behind the number: reference, created, category, subcategory, requested/approved/paid AED, status, paid_date, payment_voucher, attachments; newest first, up to 20, `total_records` from count(*) OVER () in the same query; person_reference/name_en added per record), `evidence_calls` (0 or 1, NOT counted in sql_calls / the 2-call cap) and `block` (kpi / bar / donut / line / timeline / table chosen by app/blocks.py from the QuerySpec's shape per START_HERE). Evidence uses the same person, period and filters, in the first metric's own window and base filter (compiler.build_evidence); it is null for grouped answers (rows are the evidence), and evidence/block are null for non-answers. Tests: one per block kind and "evidence for Q001 lists P001's 9 paid requests" (total 47,000).

## App endpoints (item D)
app/screens.py + app/server.py: GET /api/home, /api/requests (+/{id}), /api/people (+/{ref}) with the contract's shapes; role=staff|approver changes only the pending label ("In Progress" / "Pending"); CORS for http://127.0.0.1:5190 and http://localhost:5190; /files serves seed/attachments. Definitions where the contract was silent: by_category count = paid grants, amount = gross paid AED (Total Assistance = gross paid, all time); /api/requests `q` also matches the person reference (P001), name_en/name_ar substring, Emirates ID; profile `range` = requests CREATED in the last N days ending on the as_of date (7d = 2026-12-01..07) and the profile total/by_category are over those requests; initials skip "Al". `story` column added to requests (NULL until Phase 2b) and `attachments_count` to the view. The read-only engine now uses NullPool (the cached SQLite engine logged cross-thread close errors under FastAPI's threadpool). Tests: every shape, filters, paging, search by name/ref/Emirates ID, role labels, 404/422, CORS, /files.

## Voice + cloud provider (item F)
- `POST /api/voice` (multipart `audio`; webm, m4a, wav and a few more): ffmpeg (present at /opt/homebrew/bin) decodes to 16 kHz mono wav, mlx-whisper transcribes, returns {text, lang en|ar, ms}. The model loads once; the server warms it in a background thread at startup (first-ever call 14-27 s incl. download). STT_MODEL env selects the model; default mlx-community/whisper-large-v3-turbo. Measured on 5 s of synthetic speech (macOS `say`, Samantha / Majed), warm: whisper-small 255 ms EN, 280-298 ms AR; large-v3-turbo 719 ms EN, 723-734 ms AR; through the HTTP endpoint (incl. ffmpeg decode) about 0.75-0.83 s for m4a, webm and wav. Both get Arabic partly wrong on TTS audio ("كم من حتى أستلم" for "كم منحة استلم"): real microphone speech is needed to judge; whisper-small is 2.7x faster if latency matters more.
- `provider` on /api/ask: `local` (today's path) or `cloud` = `codex exec` on this machine, non-interactive, `--output-schema` with the QuerySpec schema, `--ephemeral`, read-only sandbox, prompt on stdin, no API key read. It works: OpenAI strict mode needs a converted schema (every property required with optional ones nullable, oneOf -> anyOf, const -> enum, no default/format); app.llm.strict_schema does that and the nulls are dropped again before Pydantic. Latency about 7.5-8.6 s per question (vs 0.6 s local 4B), model name reported as "codex-cli". Failure (CLI missing, timeout) returns status error, stage llm. `model` is now optional in the request (required for local; cloud ignores it).
Tests use a fake STT/Codex (no model, no network); ffmpeg tests skip if ffmpeg is absent.
