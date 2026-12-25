# Hosted mobile demo (branch feat/hosted-mobile)

Ready to deploy, proven locally in Docker. Not deployed, not pushed.

## Changed
- `HOSTED=1`: OpenAI for the model, Google for audio, nothing else. Local use unchanged (SQLite).
- Postgres with `DATABASE_URL`, everything in schema `people_assistance`; queries run in read-only transactions.
- Private link gate (`ACCESS_CODE`), noindex, robots.txt, daily paid-call cap, rate limit, size limits, dev tools off.
- No visitor write path exists (database read-only), so visitors cannot spoil the data.
- One image (`Dockerfile`), `render.yaml`, `compose.hosted.yml` (web + throwaway Postgres 17).
- "Synthetic data" label; real-sounding government names and utility removed from data and three document images; person portraits left out of the image.

## Evidence (25 Dec)
- Linux tests including Postgres 17: 498 passed. Windows: 484 passed, 11 skipped, 3 failed (the same 3 fail without these changes).
- Postgres, non-superuser owner: repeat load safe; another app's `public` table untouched; oracle SQL equals `golden/expected.json`; 59 recorded model outputs and the share queries give identical results on SQLite and Postgres (replay: 55 pass).
- Live golden run on gpt-6-luna against the Postgres build: **55/59**, average 1.8 s (replaces the earlier 54/59 on SQLite).
  - Q060 cash share: shows the right figure, 27.36% (AED 223,860 of AED 818,170); judged wrong because the oracle expects a row labelled "cash".
  - Q083: right person and gap, count column missing (unchanged).
  - Q049 and Q087: answered "unsupported", caused by the new prompt wording. One prompt line was added afterwards and both passed a single live re-check; the full run was not repeated.
- Shares: a percentage divides by the total without the measured filter, and says "I can't answer that yet" when that total is not certain. Four new share questions live (cash in Arabic, women, surgery within medical, one person) matched SQL.
- Not covered: a period as the part ("what percentage of this year's cash was in March") cannot be expressed; the answer prints both amounts, so check them.
- iPhone size, Chromium: typed English and Arabic (RTL), ambiguous name, chart, case record and document, desktop centred; no sideways scroll at 390 px, inputs 16 px or larger, no page errors. WebKit: gate, home and one typed question.
- Voice, Chromium, **Google stubbed**: English and Arabic recorded in the browser, transcoded to FLAC, answered, reply played after the tap; also the `audio/mp4` recording route (Opus inside, as Chromium produces). Real AAC m4a decoded by ffmpeg and reached Google.
- Outbound connections seen: api.openai.com and the database only (Google calls when audio is used). No local AI attempts.
- Memory 59-70 MB of 512; web start 1.9 s; first start with data load 4.6 s; typed answers 1.5-2.0 s.
- Screenshots: `G:\Haitham\lab-data\demo-test\2026-12-25\assist-hosted\`.

## Not proven
- Real Google speech, both directions: the key returns 403 PERMISSION_DENIED (likely billing off). After enabling: `python scripts/prove_google.py <url> <code>`.
- A real iPhone or Android phone; microphone in Safari over HTTPS.
- Supabase itself and Render (only a local Postgres 17 and Docker).

## Deploy
1. Enable billing and Cloud Speech-to-Text + Text-to-Speech on the Google key.
2. Push the branch; in Render create a Blueprint from `render.yaml` (or change `branch` after merging).
3. Set `DATABASE_URL` (Supabase session pooler, port 5432), `ACCESS_CODE` (long random; **without it the app is public**), `OPENAI_API_KEY`, `GOOGLE_STT_API_KEY` (and `GOOGLE_TTS_API_KEY` if different). Already set in the file: `HOSTED`, `DB_SCHEMA`, `OPENAI_MODEL`, `DAILY_PAID_CALL_CAP`, `RATE_LIMIT_PER_MINUTE`. Optional: `OPENAI_REASONING_EFFORT`.
4. Open `https://<app>/?k=<code>` and run the proof command.

## Limits
- Cap and rate counters reset on restart or spin-down: also set a budget on the OpenAI project.
- The free plan sleeps when idle; open the link shortly before showing it.
- The visitor address comes from proxy headers and can be faked; one worker.
- Uses at most 5 database connections from the shared Supabase pooler.
- Reload data: `HOSTED=1 DATABASE_URL=... python scripts/load_data.py --postgres`.
