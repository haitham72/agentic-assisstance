"""Shared helpers for the composable-sql skill: paths, read-only DB access, sanitizing, leak check.

Everything that may leave this machine (failed questions, sample rows, docs) goes through sanitize_text(),
and the exact text that is sent must pass leak_check() immediately before sending.
leak_check fails closed: Arabic name tokens are matched as plain substrings (Arabic prefixes such as
و ب ل ف ك ال attach to the word, so a word-boundary match would miss "لأحمد"), so over-redaction is expected.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]          # repo root: <root>/.claude/skills/composable-sql/scripts/
sys.path.insert(0, str(ROOT))

from app import db as appdb  # noqa: E402

REPORTS = ROOT / "reports"
FAILED_LOG = REPORTS / "failed_queries.jsonl"
PROPOSALS = REPORTS / "proposals"

NAME_PARTICLES = {"al", "bin", "bint", "abu", "ibn", "the", "and"}     # shared by many names, not identifying alone
ARABIC = re.compile(r"[؀-ۿ]")
TASHKEEL = "[ً-ٰٟـ]*"                               # optional harakat / tatweel between letters
# Generic identifier patterns. Repo-specific ones (plates, policy numbers, ...) belong in extra_patterns().
GENERIC_PATTERNS = {
    "<EID>": re.compile(r"784-\d{4}-\d{7}-\d"),
    "<REF>": re.compile(r"\bP\d{3}\b"),
    "<EMAIL>": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "<PHONE>": re.compile(r"(?:\+|00)?971[\s-]?\d[\d\s-]{7,10}\d|\b05\d[\s-]?\d{3}[\s-]?\d{4}\b"),
    "<IBAN>": re.compile(r"\bAE\d{2}[\s]?(?:\d[\s]?){19}\b"),
}
_AR_CLASS = {"ا": "[اأإآٱ]", "أ": "[اأإآٱ]", "إ": "[اأإآٱ]", "آ": "[اأإآٱ]", "ى": "[ىي]", "ي": "[ىي]",
             "ة": "[ةه]", "ه": "[ةه]"}


def extra_patterns():
    """Hook for repo-specific identifier patterns: {placeholder: compiled regex}."""
    return {}


def _patterns():
    return {**GENERIC_PATTERNS, **extra_patterns()}


def _word(term):
    return re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.I)      # Latin names: whole word only


def _arabic_substring(token):
    """Fail-closed pattern for an Arabic token: any alef/ya/ta-marbuta spelling, harakat allowed between letters,
    and NO word boundary, so attached prefixes (و ب ل ف ك ال) cannot hide it."""
    return re.compile(TASHKEEL.join(_AR_CLASS.get(ch, re.escape(ch)) for ch in token))


def _term_regex(term):
    return _arabic_substring(term) if ARABIC.search(term) else _word(term)


def sensitive_terms():
    """(full_names, name_tokens, refs, emirates_ids) read from the people table."""
    conn = appdb.ro_connect()
    try:
        rows = conn.execute("SELECT reference, name_en, name_ar, emirates_id FROM people").fetchall()
    finally:
        conn.close()
    full, tokens, refs, eids = set(), set(), set(), set()
    for ref, en, ar, eid in rows:
        refs.add(ref)
        if eid:
            eids.add(eid)
        for name in (en, ar):
            if not name:
                continue
            full.add(name.strip())
            for tok in re.split(r"\s+", name.strip()):
                if len(tok) >= 3 and tok.lower() not in NAME_PARTICLES:
                    tokens.add(tok)
    return full, tokens, refs, eids


def sanitize_text(text, terms=None):
    """Replace person names, references, Emirates IDs, emails, phones and IBANs with placeholders (best effort;
    the leak check is the gate)."""
    full, tokens, refs, eids = terms or sensitive_terms()
    out = str(text)
    for e in sorted(eids, key=len, reverse=True):
        out = out.replace(e, "<EID>")
    for placeholder, rx in _patterns().items():
        out = rx.sub(placeholder, out)
    for name in sorted(full, key=len, reverse=True):          # longest first so "Ahmed Al Mansoori" goes before "Ahmed"
        out = _term_regex(name).sub("<PERSON>", out)
    for tok in sorted(tokens, key=len, reverse=True):
        out = _term_regex(tok).sub("<PERSON>", out)
    return out


def leak_check(text, terms=None):
    """Return what is still present in text (empty list = clean). Fails closed for Arabic (substring match)."""
    full, tokens, refs, eids = terms or sensitive_terms()
    found = set()
    for t in full | tokens | refs | eids:
        if _term_regex(t).search(text):
            found.add(t)
    for placeholder, rx in _patterns().items():
        if rx.search(text):
            found.add(f"<{placeholder.strip('<>').lower()} pattern>")
    return sorted(found)
