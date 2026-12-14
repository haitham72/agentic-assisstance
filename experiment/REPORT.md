# SQLDatabaseToolkit vs compiler: A/B log (branch experiment/sqldb-toolkit)

20 questions (10 golden-hard, 10 new), one run each, no thinking, sequential, same row-level grader. Raw data: results.json (4B), results_9b.json (9B).

| Model | Pipeline | Golden pass | New pass | Avg ms | Median ms | p90 ms | Max ms |
|---|---|---|---|---|---|---|---|
| qwen3.5-4b | old (compiler) | 8/10 | 3/10 | 543 | 498 | 591 | 1450 |
| qwen3.5-4b | library (toolkit) | 2/10 | 4/10 | 5758 | 5195 | 10251 | 12252 |
| qwen3.5-4b | library SQL queries/question | | | avg 1.5 | | | max 3 |
| qwen3.5-9b | old (compiler) | 9/10 | 1/10 | 3440 | 3042 | 6252 | 8014 |
| qwen3.5-9b | library (toolkit) | 2/10 | 6/10 | 24963 | 14480 | 52423 | 95855 |
| qwen3.5-9b | library SQL queries/question | | | avg 2.0 | | | max 5 |

Notes: library 4B had 3 runs hit the 14-step limit; ties in N07 make it ambiguous; N01/N04/N08 library answers were right in a different shape (strict grader fails them).
## v2: views + glossary, and a blind test (Qwen 3.5 9B, one run each, `results_v2_9b.json`)

Blind test T01-T10 was written before the views/glossary variant existed (no ties, answers from hand-written SQL).

| Pipeline | Blind test (strict) | Avg ms | Median ms | Max ms |
|---|---|---|---|---|
| Library on raw tables (A) | 8/10 | 10,069 | 9,150 | 15,554 |
| Library on v_exec_* views + glossary (B) | 5/10 | 26,786 | 21,200 | 80,783 |
| Compiler (old) | 3/10 (6 confident wrong answers) | 2,816 | 2,830 | 5,129 |

Dev set (20 seen questions): B 7, A 8, compiler 10. Strict grader failures accepted as right-in-another-shape (name instead of P-ref, top row plus extra rows) lift A to about 10/10 and B to about 8/10 on the blind test, so A still wins.
Why B lost (partly untested): the views have no refund-date column (T01), B returned a list instead of a count (T07), and 40-column views inflate schema/sample prompts and query count (up to 7 queries). The glossary did not fix Q088/Q069/Q090.
A hybrid "compiler if it answers, else library" scored 3/10: the compiler answers (status `answer`) even when wrong, so failure detection must not rely on status.

## Conclusions
- Keep the compiled QuerySpec as the main path; extend its form with general primitives (duration metrics, refund-date metrics, set questions: in both periods / never). Library = rare fallback with the SQL shown.
- Model size helps free SQL most (4B to 9B: library new-question score 4 to 6) but not business-rule logic (hard questions 2/10 on both).
- Do not add views+glossary to the library. Judge changes on a fresh blind set and on wrong-number rate, not pass count.
- The failure loop (log, sanitized packet, cloud proposal, approval, branch, LM Studio test) is the `composable-sql` skill in `.claude/skills/composable-sql/`.
- Reuse ideas worth borrowing from other agent code reviewed: ask the model for indices/ids and let code materialize the output; a shared token budget plus 429 retry-after parsing and jittered backoff for cloud calls; clip/normalise inputs before prompting; fail closed (not open) when a filter step cannot parse the model.
