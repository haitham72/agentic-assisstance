from app import prompt
from app.metrics import METRICS
from app.schema import QuerySpec


def test_every_example_validates():
    for q, ctx, spec in prompt.EXAMPLES:
        QuerySpec.model_validate(spec)
        QuerySpec.model_validate_json(prompt._j(spec))


def test_examples_do_not_reuse_golden_questions():
    import json
    from pathlib import Path
    golden = {q["question"].lower() for q in json.loads(
        (Path(__file__).resolve().parent.parent / "golden" / "questions.json").read_text())}
    assert not [q for q, _, _ in prompt.EXAMPLES if q.lower() in golden]


def test_prompt_lists_all_metrics_and_stays_small():
    text = prompt.render_prompt()
    for name in METRICS:
        assert f"- {name}:" in text
    assert prompt.prompt_tokens() <= 3500
    assert "{" in text and "{{" not in text


def test_user_message_context():
    assert prompt.user_message("q", None) == "q"
    m = prompt.user_message("and last year?", {"person_reference": "P001", "name_en": "Ahmed", "query_spec": {"metrics": ["paid_count"]}})
    assert "previous person = P001 (Ahmed)" in m and '"metrics":["paid_count"]' in m
    assert "previous person = none" in prompt.user_message("q", {"person_reference": None, "name_en": None, "query_spec": {}})
