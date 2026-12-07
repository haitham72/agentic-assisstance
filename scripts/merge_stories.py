#!/usr/bin/env python3
"""Merge stories from Plan/deepseek/* (JSONL or Markdown) and seed/long_stories.jsonl into seed/long_stories.jsonl."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIEFS_PATH = ROOT / "seed" / "story_briefs.jsonl"
OUT_PATH = ROOT / "seed" / "long_stories.jsonl"
DEEPSEEK_DIR = ROOT / "Plan" / "deepseek"

MD_HEADING = re.compile(r"^##\s+(B\d{4})\b.*$")
ASCII_WORD = re.compile(r"[A-Za-z]{2,}")


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_file(path: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    for line in lines:
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
            except ValueError:
                continue
            bid = obj.get("brief_id")
            txt = obj.get("text")
            if isinstance(bid, str) and isinstance(txt, str) and txt.strip():
                found[bid] = _clean_text(txt)
    if found:
        return found

    cur_bid = None
    buf: list[str] = []

    def _flush():
        nonlocal cur_bid, buf
        if cur_bid and buf:
            txt = _clean_text(" ".join(buf))
            if txt:
                found[cur_bid] = txt
        cur_bid = None
        buf = []

    for line in lines:
        s = line.strip()
        m = MD_HEADING.match(s)
        if m:
            _flush()
            cur_bid = m.group(1)
        elif s == "---":
            _flush()
        elif cur_bid is not None and s:
            buf.append(s)
    _flush()
    return found


def _compress_ranges(missing_ids: list[str]) -> list[str]:
    if not missing_ids:
        return []
    nums = [int(x[1:]) for x in missing_ids]
    ranges = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"B{start:04d}" if start == prev else f"B{start:04d}–B{prev:04d}")
            start = prev = n
    ranges.append(f"B{start:04d}" if start == prev else f"B{start:04d}–B{prev:04d}")
    return ranges


def main():
    briefs = {b["brief_id"]: b for b in (json.loads(l) for l in BRIEFS_PATH.read_text(encoding="utf-8").splitlines() if l.strip())}
    merged: dict[str, str] = {}

    sources = []
    if OUT_PATH.exists():
        sources.append(("seed/long_stories.jsonl", OUT_PATH))
    if DEEPSEEK_DIR.is_dir():
        for p in sorted(DEEPSEEK_DIR.iterdir(), key=lambda x: (x.stat().st_mtime, x.name)):
            if p.is_file() and not p.name.startswith("."):
                sources.append((f"Plan/deepseek/{p.name}", p))

    for label, p in sources:
        parsed = _parse_file(p)
        kept = {k: v for k, v in parsed.items() if k in briefs}
        merged.update(kept)
        print(f"Scanned {label}: {len(kept)} stories")

    warnings = []
    out_lines = []
    for bid in sorted(briefs):
        if bid not in merged:
            continue
        b = briefs[bid]
        txt = merged[bid]
        if len(txt.split()) < 20:
            warnings.append((bid, "short (<20 words)"))
        elif b["lang"] == "ar" and ASCII_WORD.search(txt):
            warnings.append((bid, f"ASCII word in ar: {ASCII_WORD.search(txt).group(0)}"))
        out_lines.append(json.dumps({"brief_id": bid, "request_id": b["request_id"], "lang": b["lang"], "text": txt},
                                    ensure_ascii=False))

    OUT_PATH.write_text("\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8")
    missing = [bid for bid in sorted(briefs) if bid not in merged]
    print(f"Wrote {OUT_PATH.relative_to(ROOT)}: {len(out_lines)} / {len(briefs)} stories")
    if warnings:
        print(f"Warnings ({len(warnings)}): {warnings[:5]}")
    else:
        print("Warnings: 0")
    if missing:
        print(f"Missing ({len(missing)}): {', '.join(_compress_ranges(missing))}")
    else:
        print("Complete: 0 missing!")


if __name__ == "__main__":
    main()
