import pytest

import generate_data
import load_data


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """Generate the CSVs and build the SQLite db in a temp dir (no data/ needed)."""
    d = tmp_path_factory.mktemp("assistance")
    generate_data.generate(d)
    load_data.load(d, d / "assistance.db")
    return d


@pytest.fixture
def db(built, monkeypatch):
    """Point the app at the temp database."""
    import app.db
    monkeypatch.setattr(app.db, "DB_PATH", built / "assistance.db")
    return built / "assistance.db"


def canned(*contents):
    """Fake LLM: returns the given JSON strings in order and records the messages it got."""
    calls = []
    queue = list(contents)

    def complete(messages, schema, thinking, model=None):
        calls.append({"messages": [dict(m) for m in messages], "thinking": thinking})
        return {"content": queue.pop(0), "reasoning": "", "model": "fake-model", "ms": 5,
                "thinking_effective": False, "usage": {}}
    complete.calls = calls
    return complete
