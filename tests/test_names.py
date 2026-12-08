"""Name matching for misheard / misspelled names (speech-to-text mangles Gulf names).
Cases from the 2026-12-08 reviewer evaluation; every name is from the synthetic data (seed 42).
exact = every word is in one person's name (normalized); auto = a full name that fits ONE person clearly
(answered with a "Closest match" note); suggest = "did you mean" candidates; none = not a name we know."""
import pytest

from app import agent, people


@pytest.fixture(autouse=True)
def _fresh(db):
    yield


RASHIDS = ["P013", "P047", "P078"]

CASES = [
    # exact, incl. Arabic spelling variants (hamza, taa marbuta, missing ال) and a joined "alketbi"
    ("Ahmed Al Mansoori", "exact", ["P001"]),
    ("احمد المنصوري", "exact", ["P001"]),
    ("أحمد المنصوري", "exact", ["P001"]),
    ("ابراهيم المهيري", "exact", ["P031"]),
    ("فاطمه الزعابي", "exact", ["P002"]),
    ("راشد كتبي", "exact", ["P013"]),
    ("rashid alketbi", "exact", ["P013"]),
    ("rashid el ketbi", "exact", ["P013"]),
    ("نوره الشامسي", "exact", ["P010"]),
    ("عايشة النعيمي", "exact", ["P004"]),
    ("Saeed", "exact", ["P015", "P039", "P070"]),
    ("سعيد", "exact", ["P015", "P039", "P070"]),
    ("علي", "exact", ["P019", "P049", "P080"]),             # first names win over the family name Al Ali
    ("Sara", "exact", ["P005", "P006"]),
    # a misheard full name that fits one person: answered, with a note
    ("roshet al ketbe", "auto", ["P013"]),
    ("rashed al ketbi", "auto", ["P013"]),
    ("راشيت الكتبي", "auto", ["P013"]),
    ("kaled al suwaidi", "auto", ["P007"]),
    ("khalit al suwaidi", "auto", ["P007"]),
    ("saeed al dhahery", "auto", ["P015"]),
    ("fatma al zabi", "auto", ["P002"]),
    ("maryam al kaabi", "auto", ["P008"]),
    ("mariam al kaaby", "auto", ["P008"]),
    ("ahmad al mansouri", "auto", ["P001"]),
    ("hammad al mansoori", "auto", ["P017"]),
    ("nora al shamsi", "auto", ["P010"]),
    ("ebrahim al muhairi", "auto", ["P031"]),
    ("mohamed al balushi", "auto", ["P003"]),
    ("yusuf al rumaithi", "auto", ["P009"]),
    ("ayesha al nuaimi", "auto", ["P004"]),
    ("umer al falasi", "auto", ["P011"]),
    ("lateefa al muhairi", "auto", ["P014"]),
    ("maytha al ali", "auto", ["P018"]),
    ("maitha al aly", "auto", ["P018"]),
    ("shamma al qubaisy", "auto", ["P020"]),
    # first name only, or two people with the same name: always ask
    ("roshet", "suggest", RASHIDS),
    ("roshent", "suggest", RASHIDS),
    ("rochel", "suggest", RASHIDS),
    ("rushet", "suggest", RASHIDS),
    ("roshan", "suggest", RASHIDS),
    ("russia", "suggest", RASHIDS),                          # weak, but only ever a "did you mean"
    ("rashed", "suggest", RASHIDS),
    ("sayeed", "suggest", ["P015", "P039", "P070"]),
    ("sarah", "suggest", ["P005", "P006"]),
    ("rashed al muhairi", "suggest", ["P047", "P078"]),      # identical names: never auto-picked
    ("rasheed al muhairy", "suggest", ["P047", "P078"]),
    ("kaled", "suggest", ["P007"]),
    ("umer", "suggest", ["P011", "P045", "P076"]),
    # not a known name
    ("merchant", "none", []),
    ("rush it", "none", []),
    ("abdullah", "none", []),
]


@pytest.mark.parametrize(("said", "kind", "refs"), CASES, ids=[c[0] for c in CASES])
def test_name_plan(said, kind, refs):
    assert people.plan_name(said) == (kind, refs)


@pytest.mark.parametrize("question", [
    "How many divorced women are there?", "Which beneficiaries qualify for office help?", "who is behind on payments",
    "How much was paid this month?", "What is the total amount requested?", "Show amounts paid over the dataset",
    "Who received the most assistance from us?", "كم عدد النساء اللواتي حصلن على مساعدة طبية هذا العام؟",
])
def test_questions_without_names_name_nobody(question):
    assert agent._question_names(question) == []


def test_normalization():
    assert people.norm("أحمد") == people.norm("احمد") and people.norm("فاطمة") == people.norm("فاطمه")
    assert people.norm("المنصوري") == "منصوري" and people.norm("على") != people.norm("علي")    # "on" is not Ali
    assert people.name_words("Rashid AlKetbi") == ["rashid", "ketbi"]
    assert people.sound_key("kaled") == people.sound_key("Khalid")
    assert people.sound_key("ebrahim") == people.sound_key("Ibrahim")
    assert people.sound_key("umer") == people.sound_key("Omar")
    assert people.sound_key("راشيت") == people.sound_key("راشد")
