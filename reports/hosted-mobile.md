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
- Linux tests including Postgres 17: 452 passed. Windows: 439 passed, 10 skipped, 3 failed (the same 3 fail without these changes). Web type-check and build pass.
- Postgres, non-superuser owner: repeat load safe; another app's `public` table untouched; oracle SQL equals `golden/expected.json`; 59 recorded model outputs give identical results on SQLite and Postgres (54 pass); screens and name matching identical.
- One live golden run on gpt-6-luna (made on the SQLite build, before the Postgres port): **54/59**, average 1.7 s.
  - Q004 lifetime total for one person: answered "unsupported" (expected 47000).
  - Q060 cash share of this year: **wrong number**, cash 100% (expected 27.36%).
  - Q083 two or more grants with short average gap: right person and gap, count column missing.
  - Q105 category breakdown for two people: unsupported.
  - Q107 (Arabic) combined 2024 total for two people: unsupported.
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
