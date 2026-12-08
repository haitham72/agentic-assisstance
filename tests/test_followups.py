"""Follow-ups after a person question (Ahmed, P001) when the model DROPPED the person.
keep  = the app puts the previous person back (short follow-up, or the question points back to him);
model = a full question of its own: nothing is forced, the model's reading stands (here: everyone);
everyone = explicit widening, or not a follow-up at all."""
import pytest

from app import agent
from app.schema import QuerySpec

CTX = {"person_reference": "P001", "name_en": "Ahmed Al Mansoori",
       "query_spec": {"person": {"reference": "P001"}, "metrics": ["paid_count"],
                      "period": {"mode": "preset", "preset": "all_time"}}}

KEEP, MODEL, EVERYONE = "keep", "model", "everyone"
CASES = [
    # short follow-ups: keep
    ("and for medical only?", KEEP), ("what about this year?", KEEP), ("What about last year?", KEEP),
    ("and last month?", KEEP), ("only cash?", KEEP), ("then for 2025?", KEEP), ("same for medical", KEEP),
    ("and approved only?", KEEP), ("how about rejected ones?", KEEP), ("also this month?", KEEP),
    ("ماذا عن هذا العام؟", KEEP), ("وللمساعدات الطبية فقط؟", KEEP),
    # pointing back (pronoun, Arabic pointer word, subjectless verb): keep
    ("how much did he get last year?", KEEP), ("And how many did he get last year?", KEEP),
    ("What was his interval this year?", KEEP), ("show his requests", KEEP),
    ("كم منحة حصل عليها؟", KEEP), ("كم استلم هذا العام؟", KEEP), ("لديها طلبات معلقة؟", KEEP),
    # full questions of their own: the model decides
    ("And how many grants were paid this year?", MODEL), ("And who received the most?", MODEL),
    ("Then show the top 10 beneficiaries", MODEL), ("Also, how much was paid last month?", MODEL),
    ("What about the total paid this year?", MODEL), ("And how many requests are pending?", MODEL),
    ("What about how many people got medical help?", MODEL), ("Only show me pending requests", MODEL),
    ("And which category had the most money?", MODEL), ("ماذا عن أكثر شخص استلم؟", MODEL),
    ("وكم تم دفعه هذا العام؟", MODEL),
    # explicit widening / not a follow-up
    ("Same question for 2025 overall", EVERYONE), ("How many grants were paid this year?", EVERYONE),
    ("Who received the most?", EVERYONE), ("كم منحة دفعت هذا العام؟", EVERYONE),
]


@pytest.fixture(autouse=True)
def _fresh(db):
    yield


@pytest.mark.parametrize(("question", "expected"), CASES, ids=[c[0] for c in CASES])
def test_follow_up_keeps_the_person_only_when_it_should(question, expected):
    follow_up = agent.is_follow_up(question, CTX)
    spec = QuerySpec.model_validate({"person": None, "metrics": ["paid_count"],
                                     "period": {"mode": "preset", "preset": "this_year"}})
    out = agent._ground_people(question, spec, follow_up, False, CTX if follow_up else None)
    kept = out.person is not None and getattr(out.person, "reference", None) == "P001"
    assert kept == (expected == KEEP)


@pytest.mark.parametrize("word", ["عليها", "عليه", "لديها", "منها", "له"])
def test_arabic_pointer_words_are_never_names(word):
    assert agent._question_names(f"كم منحة حصل {word}؟") == []
