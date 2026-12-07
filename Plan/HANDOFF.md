# Lead handoff: People Assistance (2026-12-07, end of session)

You are taking over as **lead/orchestrator**. The user runs several coding agents and pastes your prompts into them. You plan, verify and integrate; you don't hand-write the bulk of the code. Read this file, then `CLAUDE.md`, `Plan/START_HERE.md`, `Plan/API_CONTRACT.md`, `Plan/DESIGN.md` and `Plan/INTAKE_EXTRACTION.md`.

## 1. What the project is
- **The domain.** A Sheikh's charity office gives assistance to people in need, in three categories: **Cash / Office / Medical**. A request is submitted, then approved, rejected or put on hold, then paid, and is sometimes partly refunded.
- **The product.** A voice-first assistant. The Sheikh asks "What did we give Ahmed?" and gets an exact answer plus a chart plus the **proof**: the request records and their document photos.
- **Why it exists.** It's the trimmed successor of the user's HAV fleet project (`~/VsCode/HAV`), where LLM-written SQL failed. **At an investor pitch, one HAV query took 80 s and then returned a wrong answer.** This project proves the "typed composable query" approach on local models first. The plan is to port it back to HAV later: HAV's `Plan/plans/fleet_agent_architecture.md` has a "§0 Findings from the People Assistance testbed" section to fill in.
- **Status.** Phase 1 (the engine) is mostly done, and the backend API for the app is built. **The React app is being built by the agent "Sol"** and isn't verified yet. The investor demo is the goal, ideally soon.

## 2. Architecture (keep it)
```
voice ─► /api/voice (STT) ─► text
question ─► LLM fills a strict Pydantic QuerySpec (JSON schema enforced) ─► Python validates
  ─► Python resolves the person ("which Saeed?" clarify) + the dates (DateRange, frozen as_of)
  ─► SQLAlchemy Core compiles the SQL over read-only SQLite views ─► rows
  ─► Python writes the answer sentence (template) + evidence records + a visual block + follow-up suggestions
```
- **The LLM never writes SQL, dates, IDs or the answer text.** It's called once per question, plus at most one repair.
- **Data:** SQLite `data/assistance.db` (git-ignored, rebuilt by `scripts/`): 80 synthetic people and about 1.2k requests, shaped like the screens. Later it moves to Supabase (Postgres) on Vercel, which is a connection-URL change.
- **Python layout:**
  - `app/`: `metrics.py` (the single source for metric definitions), `dates.py`, `schema.py` (QuerySpec), `compiler.py`, `people.py`, `llm.py`, `prompt.py`, `agent.py`, `blocks.py`, `screens.py`, `voice.py`, `bench.py`, `compare.py`, `server.py` (FastAPI on **:8765**)
  - `scripts/`: `generate_data.py`, `load_data.py`, `build_expected.py`, `run_matrix.py`, `demo_check.py` (if item H is done)
  - `golden/`: `questions.json` (101 questions with intents), `oracle.sql` (written by hand, **base tables only**), `expected.json` (51 questions), `holdout.json` (20 reworded questions for gate G3; **never tune against it, and never show it to the builder agent**)
  - `seed/`: `stories.jsonl` (360 short story templates), `attachments/tiles/` (45 document images, from Higgsfield, watermarked SAMPLE) plus `manifest.json` (13 cases; the full grids are git-ignored)
- **Pages:** `web/index.html` is the old tester page (served at :8765/, dev use only). `app-web/` is the **React app, Sol's job** (Vite, port **5190**).

## 3. Hard rules (the user was emphatic about these)
- **Cloud LLM = the Codex CLI** (`codex exec --output-schema`), signed in on this PC. **Cloud STT and TTS = Google Cloud.** **Never use the OpenAI API** (the key has no credit). The user had to repeat this many times.
- **The app has two switches, as in HAV.** Model: Local (Qwen in LM Studio) or Cloud (Codex CLI). Audio: Local (mlx-whisper STT; Kokoro for English TTS, container `pa-kokoro-tts` on :8031; macOS `say -v Majed` for Arabic) or Cloud (Google STT v1 + TTS v1).
- **Thinking: Instant | Medium | High**, ChatGPT-style. Instant is the default and means 0 reasoning tokens. Medium is 200 and High is 500, applied by budget forcing in `app/llm.py`. It applies to local only.
- **Google keys** live in this repo's `.env` (`GOOGLE_STT_API_KEY`, `GOOGLE_TTS_API_KEY` (the same key), `GOOGLE_TTS_VOICE_EN=en-US-Standard-F`, `GOOGLE_TTS_VOICE_AR=ar-XA-Standard-A`). They were copied from `.env.hav` at the user's request.
  - `.env*` is git-ignored. `.env.hav` uses CRLF line endings, so strip `\r`.
  - **HAV billing rule:** never loop Google calls. Do one English and one Arabic live check per task, and use fake transports in tests.
  - Never print secrets. Mask `AIza…` in any test output.
- **Agents:**
  - **Sonnet** is one persistent builder subagent for core backend work only. It was a subagent of the previous lead session, so **you probably can't message it**. See §6.
  - **Sol** builds the React UI.
  - **Codex "Luna"** is for bulk content only. Its React attempt was unusable and its first stories were poor.
  - **DeepSeek, Antigravity and OpenCode** are reviewers.
  - The user pastes the prompts you write for these agents. Show prompts in chat, ready to paste.
- **The user wants small, simple and verified work.** Verify every agent report yourself (rerun the tests, recompute key numbers with your own SQL) before telling the user it's done. No UI before the engine, no scope creep. HAV is a separate repo with its own rules: one branch and worktree per task, merge only when the user says so, and never touch ports 8000, 5180, 5433 or 5434.
- **Ethics, already decided and explained to the user:** gender, religion, ethnicity and nationality are stored but are **never inputs to any score**. They're used to *audit* the pre-check model. The pre-check only suggests; the Sheikh decides.

## 4. Verified results (temperature 0, `seed: 42`, sequential runs)
- **Instant, 51 questions, two identical runs:**
  - qwen3.5-4b: **45/51**, 6 wrong numbers, about 0.8 s
  - qwen3.5-9b: **47/51**, 4 wrong numbers, about 2.4 s
- **Remaining failures:**
  - 4B: Q038, Q054, Q060, Q079, Q080, Q091
  - 9B: Q020, Q048, Q054, Q093
  - Next fixes go up the ladder in `reports/LOG.md`: prompt example first, then a generalised primitive, then a new primitive; never a question-specific handler.
- **Running overlapping benchmarks on one LM Studio changes outputs.** Only sequential runs count.
- **The side agent's warning is correct, and it's the main risk:** Python's arithmetic is exact, but if Qwen *misreads* the question (wrong period, net instead of gross), the app gives a precise answer **to a different question**. That's what the "wrong numbers" column counts.
  - Mitigations: every answer states its interpretation (person, metric, resolved dates), so ask Sol to show an "Interpreted as …" line; the gates require **0 wrong numbers**; rehearse the exact demo questions with `scripts/demo_check.py`.
  - An earlier claim that it "can't produce a wrong number" was overstated.
- **Gates (START_HERE):** G1 = 10/10, G2 = 20/20, G3 = 50/50 plus at least 90% on the held-out questions, all with 0 wrong numbers and two identical runs. **None are formally passed yet.**
- **Unlimited thinking** gave no gain (the 9B averaged 87 s). The 200/500 budgets **haven't been measured yet** (item C).
- **Voice:**
  - Local Whisper large-v3-turbo: about 0.75 s for a 5 s clip.
  - Google (checked once): TTS 0.6–0.9 s; STT 1.6–1.8 s. English was fine ("47,000 deer homes"). Arabic on synthetic audio was poor, which is why phrase hints are queued.

## 5. Verified data facts (useful as sanity checks)
- P001 Ahmed Al Mansoori: 9 paid grants, AED 47,000 gross, 750 refunded, 46,250 net, 2026 gaps `[45,0,106,153,16]` with an average of 64.0.
- Top beneficiary: Q031 this year P078 (58,420); Q033 last year P064 (51,360).
- Paid this year: AED 818,170 to 55 people.
- Name clarifications: "Saeed" matches 3 people (P015, P039, P070); "Sara Al Hashimi" matches 2 (P005, P006).
- `as_of` is frozen at 2026-12-07 23:59:59, Dubai time.

## 6. Work in flight. If the Sonnet subagent is gone, re-dispatch from here.
**User's instruction for the hand-over:** if the previous Sonnet builder finished its queue, that's fine; just verify its work. If it didn't, **the new lead spins up its own subagents** to check what exists and to finish the remaining items below. Use one persistent builder for core backend work and queue tasks to it; don't start a new one per task. Verify every report yourself.

**Done and verified (by me, with my own SQL and test runs):** steps 0–5; Iteration 2 (required keys, the `unsupported` escape, compare_to, show_share, approval_rate, having, gaps mode); the queue-0 fixes; data reshaped to match the screens (office, on_hold, Emirates ID, AssistanceReq refs, vouchers); evidence + block; app endpoints; voice and the early provider work.

**Queued to Sonnet, status unknown.** Check `reports/LOG.md` and `git diff` first.
- **C: the thinking-modes matrix.** Both models × Instant, Medium and High (plus an internal `adaptive`), 51 questions, two identical **sequential** runs. Report score, wrong numbers, avg and p95 ms, reasoning tokens, and fixed/broken questions compared with Instant. Also tokens per second. It was mid-implementation at commit time, with 4 new tests failing.
- **I: switches and suggestions.**
  - Model switch (`llm`): local, or cloud = Codex CLI with a 12 s timeout and one fallback to local, `"fallback": "local"`.
  - Audio switch (`audio_mode`): local, or cloud = Google STT/TTS with `speechContexts` phrase hints (all beneficiary names in EN and AR, plus منحة, مساعدات, دراهم…). Also a Whisper `initial_prompt`.
  - Kokoro container `infra/kokoro.yml` (`ghcr.io/remsky/kokoro-fastapi-cpu:v0.10.0`, 127.0.0.1:8031→8880).
  - `suggestions`: 2–3 deterministic follow-up chips, each tested so it's guaranteed answerable.
  - **Remove any OpenAI-API code.** It was briefly requested and then cancelled.
- **H: demo safety.** `/api/tts` (204 means the browser voice takes over), `/api/health`, warm-up at startup (Whisper plus one tiny LLM call per loaded model), hard stage limits (STT 5 s, LLM 8 s Instant, TTS 2 s), and `scripts/demo_check.py` (6 end-to-end demo questions with PASS/FAIL and ms, exit 0 only if all pass).
- **E: case truth and stories.** Per `Plan/INTAKE_EXTRACTION.md` v1: a truth CaseProfile per request (E-a); `seed/story_briefs.jsonl` with about 300 briefs, 40% Arabic, every attachment case included, and deliberate `omit`s (E-b); link the attachments and fill the template stories (E-c); and a loader for `seed/long_stories.jsonl`.
- **After E:** the intake extraction E1–E2 (fully specified, reviewed by DeepSeek and merged), then the pre-check model (Phase 2b).

## 7. Prompts the user may still need
- **Sol (app)** was sent an update covering the platform (desktop browser in phone format), both switches, the answer card and the suggestion chips. **Also send Sol:** "Model Cloud = Codex CLI (not OpenAI), Audio Cloud = Google — the contract is the source of truth; add an 'Interpreted as: <person> · <metric> · <start>–<end>' line on every answer card." Sol's report hasn't been received or verified. Verify it in Chrome device mode (iPhone 14 Pro Max) against `design/*.jpg`, against the **real** backend.
- **Luna:** send the long-stories prompt **only after `seed/story_briefs.jsonl` exists**. It's in the previous lead's chat: "Create ONE file: seed/long_stories.jsonl … STRICT FACT RULES … Validate: …". If it's lost, rebuild it from §6 E-b: every brief fact appears with exact numbers, `omit` facts never appear, no invented checkable facts, length bands short 40–80 / medium 100–160 / long 180–300, Gulf Arabic for `ar`.
- **Holdout:** 10 of its 20 questions are about P001, and most include "(P001)". Consider asking Luna for 5 more diverse replacements before G3.

## 8. Security notes, so the user can act
- **Rotate the Google key.** During a test, a Python error message printed `GOOGLE_STT_API_KEY` into the previous session's transcript. It was never sent anywhere external, but it should be rotated in Google Cloud and the user's `.env.hav` / `.env` updated afterwards.
- `.env.hav` sits in the repo root and holds many secrets (Postgres password, auth secret, Maps keys, an OpenAI key). It's git-ignored now through `.env*`. It was never committed: check with `git log --all -- .env.hav`.

## 9. Repo and git state
- `origin` is `github.com/haitham72/agentic-assisstance`, and `main` was pushed at **8fa2ed0** (the phase 1 checkpoint).
- **Everything after that is uncommitted:** the plan edits (switches, intake v1, this handoff, the `.gitignore` `.env*` rule), Sonnet's later work, and Sol's `app-web/`. Commit only when the user asks. Before committing, run `uv run pytest -q` and check that `git status` shows no `.env*`.
- **Commands** (also in CLAUDE.md):
  - `uv sync`
  - `uv run python scripts/generate_data.py && uv run python scripts/load_data.py && uv run python scripts/build_expected.py`
  - `uv run pytest -q`
  - `uv run uvicorn app.server:app --port 8765`
  - `uv run python scripts/run_matrix.py all 42 off`
  - LM Studio at 127.0.0.1:1234, with qwen3.5-4b and qwen/qwen3.5-9b loaded. Keep them loaded; a cold model load was a likely cause of HAV's 80 s.

## 10. Your next steps, in order
1. Read `reports/LOG.md` and `git status`/`git diff` to see how far Sonnet got on C, I, H and E. Run `uv run pytest -q`.
2. Finish or re-dispatch C, I, H and E, in that order, verifying each one yourself.
3. Verify Sol's app end to end in Chrome device mode against the real backend. Send precise fixes.
4. Close out Instant to **0 wrong numbers**: prompt and primitive fixes, then G1, G2 and G3 (G3 uses the holdout, run by you only).
5. Run `demo_check.py`, give the user a go or no-go, and list the demo questions to rehearse.
6. Then Phase 2b (story briefs, Luna's stories, intake extraction, pre-check), and later the HAV port: fill §0 of HAV's fleet doc with the findings above.
