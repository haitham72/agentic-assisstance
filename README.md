# People Assistance

Ask questions in plain English or Arabic about charity assistance (cash, medical and office), and get answers taken straight from the database:

- "How many grants did Ahmed Al Mansoori get this year?"
- "Who received the most assistance last month?"
- "How many grants did Saeed get?" (there are 3 people called Saeed, so it asks "which one?")

A **local** LLM in LM Studio fills in a small, typed query form. Python finds the person, works out the dates and builds read-only SQL over SQLite. The model never writes SQL. All data is synthetic.

**Phase 0:** prove the engine is right before any app UI. Use the tester page to ask questions and run golden-question benchmarks across local models.

| Path | What it holds |
|---|---|
| `Plan/` | `START_HERE.md` (the plan), `API_CONTRACT.md`, `DESIGN.md`, and the reference guide |
| `app/` | The engine: metrics, dates, compiler, people lookup, LLM client, agent, bench, server |
| `scripts/` | Generate the synthetic data and load it into SQLite |
| `golden/` | Golden questions, oracle SQL, expected answers |
| `tests/` | pytest |
| `web/index.html` | The tester page |
| `data/`, `reports/` | Generated data and benchmark reports (git-ignored) |
| `design/` | App screen mockups (for a later phase) |

See `CLAUDE.md` for the commands.
