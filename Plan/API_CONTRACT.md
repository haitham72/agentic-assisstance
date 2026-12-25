# API contract — backend ⇄ tester page

The backend (`app/server.py`, FastAPI) serves `web/index.html` at `/` and the JSON endpoints below, all on the same origin at `http://127.0.0.1:8765`. Both sides build against this file. To change the contract, update this file first.

## GET /api/model
Returns the models loaded in LM Studio. The backend asks LM Studio **only when this endpoint is called**, never once per question. The page calls it once on load and again when the user clicks a ↻ refresh button. **No polling.**
```json
{"lm_studio_ok": true, "active": "qwen/qwen3.5-9b", "loaded": ["qwen/qwen3.5-9b", "qwen3.5-4b"], "cloud_model": "codex-cli", "cloud_ok": true}
```
If LM Studio can't be reached: `{"lm_studio_ok": false, "active": null, "loaded": []}`.

## POST /api/ask
```json
{"session_id": "uuid-from-browser", "question": "How many grants did Saeed get this year?", "thinking": "instant", "model": "qwen/qwen3.5-9b"}
```
`model` is required. The page has a model dropdown filled from `/api/model`'s `loaded` list, and the backend passes the name straight to LM Studio. If it isn't loaded, the result is `status: "error"`, stage `llm`.
`thinking` is `"instant"` (the default: no thinking, under 1 s), `"medium"` (200 reasoning tokens) or `"high"` (500 reasoning tokens). This is ChatGPT-style and matches HAV. The token counts live in one backend constant. A thinking mode streams the reasoning, stops at the budget, then makes one no-thinking call that includes those notes. `thinking_budget` (an integer) is still accepted for the bench. Every result carries `reasoning_tokens`.

Returns an **AskResult**. `reasoning_tokens` is how many reasoning tokens were actually used.
```json
{
  "status": "answer",
  "answer": "Ahmed Al Mansoori (P001) received 6 paid grants in 2026 (1 Jan – 7 Dec 2026).",
  "candidates": [],
  "steps": {
    "query_spec": {"person": {"name": "Ahmed"}, "metrics": ["paid_count"], "period": {"mode": "preset", "preset": "this_year"}},
    "person": {"person_reference": "P001", "name_en": "Ahmed Al Mansoori"},
    "resolved_period": {"label": "this year", "start": "2026-01-01", "end_exclusive": "2026-12-08"},
    "sql": "SELECT count(*) AS paid_count FROM v_exec_assistance WHERE ...",
    "params": {"person_id_1": "…", "start_1": "2026-01-01", "end_1": "2026-12-08"},
    "columns": ["paid_count"],
    "rows": [[6]],
    "row_count": 1,
    "truncated": false
  },
  "sql_calls": 2,
  "repairs": 0,
  "timing_ms": {"llm": 940, "db": 3, "total": 1310},
  "model": "qwen/qwen3.5-9b",
  "thinking_budget": 0,
  "reasoning_tokens": 0,
  "error": null
}
```
- `status` is one of:
  - `answer`
  - `clarify` (the name matched more than one person, or matched nobody but sounds like someone: "I couldn't find 'Roshet'. Did you mean one of these?" with sound-alike `candidates`; choosing one works the same way). A misheard FULL name that fits exactly one person (first + family name, e.g. "roshet al ketbe") is answered directly, but the answer starts with "Closest match: 'roshet al ketbe' = Rashid Al Ketbi (P013)." (spoken too) and `steps.person_match` lists `[{"said", "person_reference"}]`. Two people with the same name always get a clarify
  - `not_found` (no person matched)
  - `unsupported` (the question can't be expressed yet)
  - `chat` (greeting / thanks / small talk only: a short help reply in the question's language, no LLM call, no SQL; `spoken_summary` set)
  - `error`
- When `status` is `clarify`: `answer` holds the question back to the user (for example "I found 3 people named Saeed. Which one?") and `candidates` lists them:
  ```json
  [{"person_reference": "P015", "name_en": "Saeed Al Dhaheri", "name_ar": "سعيد الظاهري", "occupation": "Farmer", "registered_at": "2023-09-12", "total_paid_aed": 41000}]
  ```
- When `status` is `error`: `error` is `{"stage": "llm|validate|person|compile|db", "message": "..."}`. Every `steps` field can be `null` when its stage didn't run.
- `rows` holds at most 200 rows. `truncated: true` means there were more.

### Proof: `evidence` and `block` (in every `answer`)
```json
"evidence": {"total_records": 9, "records": [
  {"reference": "AssistanceReq/2026/12/0009", "person_reference": "P001", "name_en": "Ahmed Al Mansoori",
   "name_ar": "أحمد المنصوري", "created": "2026-11-10", "category": "cash", "subcategory": "emergency",
   "requested_aed": 3500, "approved_aed": 3000, "paid_aed": 3000, "status": "paid", "paid_date": "2026-12-01",
   "payment_voucher": "PV/202612/014", "attachments": []}
]},
"block": {"kind": "kpi", "title": "Paid grants", "subtitle": "2025-01-01 – 2026-12-07",
          "payload": {"value": 9, "unit": "grants", "secondary": [{"label": "Total paid", "value": 47000, "unit": "AED"}]}}
```
- `evidence.records` holds the requests behind the number, newest first, up to 20, with `total_records` giving the full count. It's `null` when the answer isn't about individual requests, for example a pure ranking. For a ranking, the rows are the evidence.
- `block.kind` is one of `kpi`, `bar`, `donut`, `line`, `timeline` or `table`.
- **`spoken_summary`**: one deterministic sentence of at most 20 words in the question’s language, built by Python for TTS (no IDs, tables, or ISO date ranges) and sent to `/api/tts`.
- **`suggestions`**: 2–3 follow-up questions shown as tappable chips, like ChatGPT. Python builds them from the QuerySpec's shape, never the LLM. Examples: "Break it down by category", "Compare with last year", "Show his documents", "Who else received the most?". Each one is `{"label", "question"}`. Tapping a chip sends `question` in the same session. The payloads:
  - `kpi`: `{value, unit, secondary[]}`
  - `bar` and `donut`: `{labels[], values[], unit}`
  - `line`: `{x[], series:[{name, values[]}], unit}`
  - `timeline`: `{items:[{date, label, amount, status}]}`
  - `table`: `{columns[], rows[]}`

## POST /api/choose
The answer to a `clarify`. The backend runs the pending question for the chosen person and returns an AskResult.
```json
{"session_id": "…", "person_reference": "P015"}
```

## POST /api/reset
`{"session_id": "…"}` clears the follow-up context and any pending clarification. Returns `{"ok": true}`.

## GET /api/questions
```json
{"total": 101, "with_expected": 8,
 "questions": [{"id": "Q001", "question": "How many grants did Ahmed Al Mansoori (P001) get till now?", "has_expected": true, "follow_up_of": null}]}
```

## POST /api/bench
Starts a **matrix run**. The run covers every combination of model and thinking budget, in order: model 1 with budget 0, model 1 with budget 100, model 1 with budget 500, then model 2, and so on. Every combination gets the **same** questions, chosen from questions that have expected answers.
- `count` is 10, 20, 30, or `null` for all.
- The same seed always picks the same questions.
- A follow-up question brings the question it follows along with it.
- `models: null` means every model loaded right now. The backend reads the list **once** when the run starts.
- `thinking` lists the modes to run. The bench also accepts `thinking_budgets` (integers, or `"adaptive"`) for experiments.
- `parallel_models: true` runs each model's combinations at the same time. Accuracy is unaffected, but latency is measured while the models compete for the GPU, and the report says so. Use `false` for runs whose timings you'll quote.
```json
{"count": 10, "seed": 42, "models": ["qwen3.5-4b", "qwen/qwen3.5-9b"], "thinking": ["instant", "medium", "high"], "parallel_models": false}
```
Returns `{"run_id": "2026-12-08T10-15-00"}`.

## GET /api/bench/{run_id}
The page checks it every second while a run is going. This only reads the backend's own progress; it never calls LM Studio.
```json
{
  "status": "running",
  "seed": 42, "count": 10,
  "combos": [
    {"model": "qwen3.5-4b", "thinking_budget": 0, "status": "done", "done": 10, "total": 10, "passed": 7, "avg_ms": 1400, "report_path": "reports/2026-12-08_1015_qwen3.5-4b_think-0_10q.md"},
    {"model": "qwen3.5-4b", "thinking_budget": 100, "status": "running", "done": 3, "total": 10, "passed": 2, "avg_ms": 5200, "report_path": null},
    {"model": "qwen/qwen3.5-9b", "thinking_budget": 0, "status": "queued", "done": 0, "total": 10, "passed": 0, "avg_ms": null, "report_path": null},
    {"model": "qwen/qwen3.5-9b", "thinking_budget": 100, "status": "queued", "done": 0, "total": 10, "passed": 0, "avg_ms": null, "report_path": null}
  ],
  "results": [
    {"model": "qwen3.5-4b", "thinking_budget": 0, "id": "Q031", "question": "Who is the top beneficiary this year?", "pass": true, "reason": "ok",
     "expected_summary": "P078 — 58,420 AED", "actual_answer": "Top by paid amount, this year (2026-01-01 – 2026-12-07): P078 … AED 58,420",
     "ms": 1210, "sql_calls": 1}
  ],
  "summary_path": null
}
```
- Each combination writes its own report when it finishes.
- When the whole run finishes, `summary_path` is set to `reports/<YYYY-MM-DD_HHMM>_matrix_<n>q.md` (per combination: `<YYYY-MM-DD_HHMM>_<model-slug>_think-<budget>_<n>q.md`). Combos also carry `avg_reasoning_tokens` and `wrong_numbers`, the count of `wrong_value` plus `wrong_rows`. A failed run adds an `error` string. `/api/reports` leaves the matrix file out; open it through `summary_path`.. That file has one table with a row per combination (score, avg ms and p95 ms) and a second table with a row per question showing pass/fail for each combination.
- `status` is `running`, `done` or `error`.
- `reason` is one of:
  - `ok`
  - `wrong_value`
  - `wrong_rows`
  - `wrong_period`
  - `invalid_spec`
  - `missed_clarification`
  - `unexpected_clarification`
  - `unsupported`
  - `llm_error`
  - `timeout`
- When the run finishes, `report_path` is set to something like `reports/2026-12-08_qwen3.5-9b_think-off_10q.md`.

## GET /api/reports
`[{"name": "2026-12-08_1015_qwen3.5-9b_think-0_10q.md", "model": "qwen/qwen3.5-9b", "thinking_budget": 0, "score": "8/10", "created": "2026-12-08T10:16:40"}]`, newest first.

## GET /api/reports/{name}
Returns the raw markdown as `text/markdown`.

---

# App endpoints (Phase 3: the React app)
These are deterministic screen data. **No LLM is involved**, and they all respond in milliseconds. Amounts are whole AED. Dates are Dubai local `YYYY-MM-DD`. Every list item uses the shared **RequestCard** shape:
```json
{"id": "uuid", "reference": "AssistanceReq/2026/11/0009", "person_reference": "P001",
 "name_en": "Ahmed Al Mansoori", "name_ar": "أحمد المنصوري", "photo_url": null, "initials": "AM",
 "category": "cash", "category_label": "Cash", "amount_aed": 3000,
 "status": "paid", "status_label": "Paid", "created": "2026-11-10", "attachments_count": 0}
```
- `amount_aed` is approved if the request was decided, otherwise requested.
- `status_label` depends on `role`: a pending request reads "In Progress" for `staff` and "Pending" for `approver`.
- Category labels: Cash, Office, Medical.

| Endpoint | Returns |
|---|---|
| `GET /api/home?role=staff\|approver` | `{"total_assistance_aed", "as_of", "by_category": [{"category", "label", "count", "amount_aed"}], "today": {"count", "items": [RequestCard]}}`. "Total Assistance" means gross paid, all time. "Today" means requests created on the as_of date. If there are none, it shows the 5 most recent, with `"label": "Latest"` instead of "Today". |
| `GET /api/requests?status=&category=&q=&limit=50&offset=0` | `{"total", "items": [RequestCard]}`, newest first. `q` matches the name, reference or Emirates ID. |
| `GET /api/requests/{id}` | RequestCard plus `subcategory`, `subcategory_label`, `description`, `story`, `requested_aed`, `approved_aed`, `paid_aed`, `is_partial`, `created_by`, `decided_by`, `decided_date`, `paid_date`, `payment_voucher`, `attachments: [{"id", "url", "kind", "caption"}]` and `precheck` (null until Phase 2b) |
| `GET /api/people?q=` | `{"items": [{"person_reference", "name_en", "name_ar", "initials", "photo_url", "occupation", "total_paid_aed"}]}` |
| `GET /api/people/{person_reference}?range=all\|7d\|30d\|90d` | `{"person": {"person_reference", "name_en", "name_ar", "initials", "photo_url", "occupation", "nationality", "emirates_id_masked"}, "total_assistance_aed", "requests_count", "by_category": [{"category", "label", "count", "amount_aed"}], "items": [RequestCard]}`. This is the Profile screen; `range` is the All Time / 7 / 30 / 90 days chips. |
| `GET /files/{path}` | Static attachment images (the `url` values above) |
| `POST /api/voice` (multipart field `audio`, webm/m4a/wav) | `{"text", "lang": "en"\|"ar", "ms", "engine"}`. The optional multipart fields are `audio_mode` (`local` by default, or `cloud`) `lang` (`en`, `ar`, or `auto` by default), and `stt_provider` (`google` by default, or `openai`; used only when `audio_mode` is `cloud`). OpenAI transcription (`OPENAI_STT_MODEL`, default `gpt-4o-mini-transcribe`) locks the language for `en`/`ar` and auto-detects for `auto`; `engine` is then `openai`. Google Cloud Speech-to-Text v1 uses en-US with English-only hints for `en`, or ar-AE with Arabic-only hints for `ar`. Only `auto` enables ar-AE as an alternative to en-US and sends hints in both languages. Cloud errors fall back to local mlx-whisper. The app then sends `text` to `/api/ask`. |
| `POST /api/ask` | As above, with `evidence` and `block`. It also takes `"llm": "local"|"cloud"` (default `local`). `local` means Qwen in LM Studio, with `model` naming the loaded model. `cloud` means the **Codex CLI** signed in on this machine (`codex exec` with `--output-schema`), and `model` is ignored. **No OpenAI API is used for the LLM** (OpenAI is only an optional cloud STT provider). Thinking modes apply to local only; cloud uses Codex's own setting. If cloud fails or times out (10 s), it falls back once to local and the result is marked `"fallback": "local"`. The result always reports `llm` and `model`. Every answer also carries `suggestions` (see below). With `local`, `model` names an LM Studio model; with `cloud`, the backend's configured cloud model is used. |

| `POST /api/tts` `{"text", "lang": "en"\|"ar", "audio_mode": "local"\|"cloud"}` | `audio/mpeg`. `local`: Kokoro (our own container) for English, and macOS `say` with the Arabic voice for Arabic, because Kokoro has no Arabic. English never falls back: Kokoro down returns **204**. The `X-TTS-Engine` header (`kokoro` \| `say` \| `google`) names the engine. `cloud`: **Google Cloud Text-to-Speech v1**, with voices from `GOOGLE_TTS_VOICE_EN` and `GOOGLE_TTS_VOICE_AR`. Any failure, or anything over 2 s, returns **204**; the app stays silent (never use browser `speechSynthesis`). |
| `GET /api/health` | `{"ok", "llm_local_loaded": [...], "llm_cloud": {"model", "ok"}, "stt": {"local", "cloud"}, "tts": {"local", "cloud"}, "warm": true}`, where each sub-field is a boolean or a short status.. The app shows a small status dot. |

**Speaking the answer (the app's job):** only auto-speak answers to **voice** questions (typed questions stay silent unless the user taps the Replay button). Send `answer.spoken_summary` (never full tables/lists) to `/api/tts` with a 2.5 s timeout. If it returns anything other than 200 or times out, stay silent — **never** fall back to the browser's `speechSynthesis`. The demo must never wait on audio or play robotic browser speech.

**Time limits (backend):** STT 5 s, LLM 8 s on Instant, TTS 2 s. A stage that exceeds its limit returns an honest error state, never a hang.

**The two switches in the app's Settings (as in HAV):**
- **Model: Local | Cloud**, sent as `llm` with every /api/ask. Local also shows the dropdown of loaded Qwen models.
- **Audio: Local | Cloud**, sent as `audio_mode` to /api/voice and /api/tts. With Cloud, **Speech-to-text: Google | OpenAI** is sent as `stt_provider` to /api/voice. `/api/health` `stt` reports `local`, `cloud` (Google key) and `openai` (OpenAI key).

Both default to Local and are remembered in localStorage. **Thinking: Instant | Medium | High** is separate, and always starts on Instant.

## Hosted mode (`HOSTED=1`, off by default)

One origin serves the built web app and the API. Model: OpenAI API (`OPENAI_MODEL`, default `gpt-6-luna`; the model fills `QuerySpec`, never SQL). Audio: Google Cloud only. No LM Studio, Kokoro, Whisper, `say` or Codex. `llm`, `audio_mode`, `stt_provider` sent by a client are ignored.

| Setting | Meaning |
|---|---|
| `DATABASE_URL` | Postgres (Supabase session pooler). Unset: SQLite |
| `DB_SCHEMA` | The app's own schema, default `people_assistance`; shared schemas are refused |
| `ACCESS_CODE` | If set, `/?k=<code>` sets a cookie; without it every page, file and API route is 401. `/api/health` returns `{"ok": true}` |
| `OPENAI_API_KEY`, `GOOGLE_STT_API_KEY`, `GOOGLE_TTS_API_KEY` | Server-side only; the STT key also serves TTS when the TTS key is unset |
| `OPENAI_REASONING_EFFORT` | Default `low`; `default` omits it |
| `DAILY_PAID_CALL_CAP`, `RATE_LIMIT_PER_MINUTE` | 300 paid calls a day (Dubai); 20 requests a visitor a minute. In memory, reset on restart. Refusal: 429 `{"status", "message"}` |

Questions are limited to 500 characters, uploads to 5 MB / 60 s. `/api/bench`, `/api/reports`, `/api/questions` are 403; docs routes are off.

Load: the container runs `python scripts/load_data.py --postgres --if-missing` on start. **Reset** (drops and reloads only this app's tables and views, in its own schema): `python scripts/load_data.py --postgres` with `HOSTED=1` and `DATABASE_URL` set. Google audio proof: `python scripts/prove_google.py <url> [code]`.

## Shares (both modes)

`QuerySpec.share_of` names the filters being measured; the whole is the same query without them. With `group_by` none the rows are `[<metric>, total, pct_of_total]` (block `kpi`, unit `%`). Grouped results keep `pct_of_total`. A percentage without a certain total returns `status: "unsupported"`.
