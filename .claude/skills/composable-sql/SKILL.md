---
name: composable-sql
description: Grow the compiled query system (QuerySpec -> compiler -> SQL) when a question can't be answered yet. Use whenever a user question comes back unsupported, gets a clarify dead-end, or is reported as a wrong number; when the user says "the app can't answer X", "add support for this kind of question", "review the failed queries", or asks for a new metric, grouping, filter or comparison; and when someone wants to fix a gap without writing a one-off handler. It logs the failure, sends a cloud model a sanitized packet (never real names or ids, only 3 random sample rows per table), gets a proposal, waits for the user's approval, then implements it on a dedicated branch and tests it on LM Studio.
---

# composable-sql

The app answers questions by letting a small local model fill a **QuerySpec** form (`app/schema.py`) that `app/compiler.py` turns into SQL. The model never writes SQL. That keeps answers valid, but it also means a question outside the form can't be answered. This skill is the loop that closes such gaps **generally** (a new metric, grouping, filter or comparison that unlocks a whole family of questions), not with a handler for one phrasing. One-off handlers look like progress and then fail on the next paraphrase, which is the overfitting we are trying to avoid.

Scripts live in `.claude/skills/composable-sql/scripts/` and run with `uv run python <script>` from the repo root. All of them read the database read-only.

## The loop

### 1. Triage: is it really a gap?
Run the question once: `uv run python -m app.agent "<question>" --model qwen3.5-4b` (LM Studio must have a model loaded; check with `lms ps`). If it answers correctly, stop: it isn't a failure. If it answers but the number looks wrong, check it against SQL you write yourself over the base tables before calling it a gap. If the question is vague, note which readings are plausible; that becomes clarification options later.

### 2. Log it
```
failed_queries.py add --question "<raw text>" --status unsupported|clarify|wrong|error|vague --reason "<why>"
```
The raw text stays in `reports/failed_queries.jsonl` (local, git-ignored). Only the `question_sanitized` field may leave the machine. The same question logged twice just raises its count, which is useful for prioritising. `failed_queries.py list` shows the backlog; when asked to "review the failed queries", list it, sort by count, and pick with the user.

### 3. Build the sanitized packet
```
sample_packet.py F001            # add --seed N to reproduce a sample
```
The packet holds the sanitized question and failure, what the form can express today (QuerySpec schema and metric registry), the data columns, and **3 random rows per table** where every identifying column is replaced by a `<column>` placeholder and only an allowlist of safe columns shows real values. The whole packet is sanitized (names incl. Arabic with attached prefixes, references, Emirates IDs, emails, UAE phones, IBANs) and then checked against every name, reference and ID in the database; Arabic tokens are matched as plain substrings, so the check over-redacts rather than misses. Repo-specific patterns (plates, policy numbers) go in `extra_patterns()` in `_common.py`. If the check fails the script writes nothing and exits 2: fix the cause (usually a new sensitive column that needs to stay off the `SAFE` allowlist) and never bypass it, because the packet goes to an external service and can't be recalled.

### 4. Ask the cloud model
```
propose.py F001 --dry-run        # look at exactly what will be sent
propose.py F001                  # claude -p with NO tools, no MCP, no skills, empty temp dir: it sees only the prompt text
```
The exact prompt is leak-checked again right before it is sent (exit 2 on any hit), so a hand-edited packet can't bypass the gate. `--via codex` exists but is opt-in: Codex's read-only sandbox blocks writes, **not reads**, so that model could read local files including the database. If codex says its configured model "is not supported when using Codex with a ChatGPT account", pass `--model <id>` (or set `COMPOSABLE_SQL_CLOUD_MODEL`) and never edit the user's `~/.codex/config.toml`. A live run takes about two minutes and a few cents.
Output: `reports/proposals/F001/proposal.md` (+ `.json`): the likely interpretation, clarification options (a/b/c), whether the current form already covers it, new primitives with the files to change, sibling questions it unlocks, test cases with oracle SQL, and risks. If `codex` is missing, propose from the packet yourself using the same fields and **don't query real rows** while doing so.

### 5. Review and get approval (stop here)
Read the proposal critically before showing it; the cloud model hasn't seen the code. Check: is it the most general fix, does it reuse an existing slot, does it respect the metric definitions in `app/metrics.py`, would it change an existing metric's meaning? Then present to the user: the proposal in plain words, the packet path, the test cases with oracle SQL, and your own concerns. **Do not implement until the user approves**, and the user's edits win. If the proposal says refuse, or the user declines, run `failed_queries.py set F001 --state rejected --note "<why>"` and, if it's cheap, suggest a clearer `unsupported` reason. If the proposal has clarification options, ask the user which reading is right and store it with `--note "clarified: ..."`; those pairs become training data later.

### 6. Implement on the dedicated branch
```
git status --short                 # must be clean; if not, stop and ask the user what to do with those changes
git switch enhance/composable-sql 2>/dev/null || git switch -c enhance/composable-sql main
```
Never implement on `main`, and never push or merge. Make the most general change that works, in this order of preference: a prompt rule or example in `app/prompt.py` (when the form already covers it), then generalising an existing primitive, then a new one in `app/metrics.py` / `app/schema.py` / `app/compiler.py`. Metrics are defined only in `app/metrics.py` and periods only in `app/dates.py`; keep it that way. Small models are sensitive to prompt length, so check `prompt_tokens()` didn't balloon.

Add the approved test cases to the golden set so the fix is permanent: next free id in `golden/questions.json`, an oracle block in `golden/oracle.sql` (`-- Qnnn value|rows|rows_unordered`), then `uv run python scripts/build_expected.py`. The golden oracle is written over the **base tables** (people, purchases, refunds) on purpose, as an independent check on the view the compiler uses. So translate the proposal's SQL yourself, confirm both versions return the same result, and show the user the expected values. The expected answer comes from this oracle, never from the new code. Don't touch `golden/holdout.json`.

### 7. Test on LM Studio, sequentially
Run one thing at a time; overlapping runs distort timing and results.
1. **Baseline first**, on the branch before your change (`git stash` if needed): `uv run python scripts/run_matrix.py all 42 0`. Note passes and wrong numbers.
2. After the change: `uv run pytest -q`, then the same matrix command, on the same loaded model.
3. Ask the proposal's `other_questions_unlocked` through `uv run python -m app.agent` and check each against SQL you wrote. These weren't used to build the fix, so they show whether it generalises.

The change passes only if: the new cases pass; golden passes don't drop; **wrong numbers don't increase**; pytest is green; the sibling questions mostly pass. Instant mode (budget 0) is the default. Only if the new cases fail completely at Instant, retry with a 200-token budget (`run_matrix.py all 42 0,200`) and report that it needed thinking, because that's a weaker fix.

### 8. Record and finish
Append a short entry to `reports/LOG.md` in its existing format (what failed, the general fix, before/after counts). Commit on `enhance/composable-sql` (that's what the branch is for), set `failed_queries.py set F001 --state implemented --note "<commit>"`, and tell the user the branch, the result table and anything that still fails. Leave merging to them.

## Why the guardrails
- **Sanitized packets with a hard leak check**: the cloud model needs the shape of the data, not the people in it, and a send can't be undone.
- **Approval before code**: a confident proposal can still change a metric's meaning for every existing question.
- **Oracle-based truth**: if the new code defines its own expected answers, a wrong definition passes its own test.
- **Wrong numbers matter more than pass counts**: a refusal is acceptable, a confident wrong figure is not.
