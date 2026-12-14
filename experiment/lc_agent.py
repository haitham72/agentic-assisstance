"""Library arm: LangChain SQLDatabaseToolkit + ReAct agent against LM Studio (local Qwen). Read-only DB.
Records the rows of the last successful query so the answer is graded exactly like the old pipeline (by rows)."""
import sys, time, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from langchain.agents import create_agent
from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_community.utilities import SQLDatabase
from langchain_openai import ChatOpenAI
from app import db as appdb
from sqlalchemy.engine.reflection import Inspector

_orig_mv = Inspector.get_materialized_view_names          # SQLite has none; langchain's view_support calls it anyway
def _safe_mv(self, *a, **k):
    try:
        return _orig_mv(self, *a, **k)
    except NotImplementedError:
        return []
Inspector.get_materialized_view_names = _safe_mv

AS_OF = "2026-12-07 23:59:59"
# Official LangChain SQL-agent prompt (docs), + the one fact the DB cannot tell it: today's date.
PROMPT = """You are an agent designed to interact with a SQL database.
Given an input question, create a syntactically correct {dialect} query to run, then look at the results and return the answer.
Unless the user specifies a specific number of examples, always limit your query to at most 10 results.
You can order the results by a relevant column. Never query for all the columns from a specific table, only ask for the relevant columns.
You MUST double check your query before executing it. If you get an error while executing a query, rewrite the query and try again.
DO NOT make any DML statements (INSERT, UPDATE, DELETE, DROP etc.).
To start you should ALWAYS look at the tables in the database to see what you can query, then query the schema of the most relevant tables.
Today's date and time is {as_of} (use this instead of the current date; timestamps are stored as 'YYYY-MM-DD HH:MM:SS' text)."""


GLOSSARY = """
DATA DEFINITIONS (use the views; they already apply these rules):
- v_exec_assistance has one row per request. v_exec_people has one row per person.
- Dates: requested_date, decided_date, paid_date (plus request_year/request_month, approval_year/approval_month, paid_year/paid_month).
  Use the date of the event being asked about: number of requests -> requested_date; decisions/approvals/rejections -> decided_date; money received -> paid_date.
- A grant / assistance received = a request with is_paid = 1. Amount received = paid_amount (gross). Net amount = net_paid_amount (paid minus refunds). Refunds = refunded_amount.
- Approved = is_granted = 1 (status approved or paid); approved amount = approved_amount. Statuses: pending, on_hold, approved, paid, rejected, cancelled.
- Categories: cash, medical, office. Each request also has a subcategory.
- Relative periods are measured from today's date given above: "this year" = Jan 1 of this year up to today; "last year" = the whole previous calendar year;
  "this month" = the 1st of this month up to today; "last month" = the whole previous calendar month; "last N days" includes today;
  "same period last year" = the same calendar dates one year earlier.
- Time is stored as text; compare with half-open ranges or use the date columns above. Never use date('now').
- People: use person_reference (e.g. P001) and name_en. For "who" questions return person_reference and name_en.
- For "which/who has the most/highest" return only the top result (and any exact ties), not a full ranking.
"""


class Recorder(SQLDatabase):
    last_rows = None
    n_queries = 0

    def _execute(self, command, fetch="all", *a, **k):
        res = super()._execute(command, fetch, *a, **k)
        if fetch == "all" and str(command).lstrip().lower().startswith(("select", "with")):
            Recorder.n_queries += 1
            Recorder.last_rows = [list(r.values()) for r in res]
        return res


VARIANTS = {"raw": (("people", "purchases", "refunds"), False, False),
            "views": (("v_exec_assistance", "v_exec_people"), True, True)}   # tables, view_support, add glossary


def build(model="qwen3.5-4b", variant="raw", think_effort="none"):
    tables, views, gloss = VARIANTS[variant]
    db = Recorder(appdb.ro_engine(), include_tables=list(tables), view_support=views, sample_rows_in_table_info=2)
    extra = {"reasoning_effort": think_effort} if think_effort else {}
    llm = ChatOpenAI(model=model, base_url="http://127.0.0.1:1234/v1", api_key="lm-studio", temperature=0,
                     seed=42, timeout=120, max_retries=0, extra_body=extra)
    tools = SQLDatabaseToolkit(db=db, llm=llm).get_tools()
    agent = create_agent(llm, tools, system_prompt=PROMPT.format(dialect=db.dialect, as_of=AS_OF) + (GLOSSARY if gloss else ""))
    return agent, db


def ask(agent, question, recursion_limit=14):
    Recorder.last_rows, Recorder.n_queries = None, 0
    t = time.perf_counter()
    err, text, steps = None, "", 0
    try:
        out = agent.invoke({"messages": [("user", question)]}, {"recursion_limit": recursion_limit})
        msgs = out["messages"]
        text = msgs[-1].content if isinstance(msgs[-1].content, str) else str(msgs[-1].content)
        steps = sum(1 for m in msgs if getattr(m, "type", "") == "tool")
    except Exception as e:                      # recursion limit, HTTP errors, tool-call parse failures
        err = f"{type(e).__name__}: {str(e)[:160]}"
    return {"rows": Recorder.last_rows, "text": text, "error": err, "queries": Recorder.n_queries,
            "tool_calls": steps, "ms": round((time.perf_counter() - t) * 1000)}


if __name__ == "__main__":
    ag, _ = build()
    print(ask(ag, sys.argv[1] if len(sys.argv) > 1 else "How many people are in the database?"))
