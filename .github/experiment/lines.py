"""Temporary (CIPW-64): what OCR read where the ground truth has a value and the parser found none.

    python lines.py <ground truth name> ...        # per file: missing and wrong values, the line they stand on
    python lines.py --pdf <file.pdf> <page> ...    # every line of these pages as the parser sees them
    python lines.py --values <folder>              # the main values of every result JSON in a folder
"""

import json
import sys
from pathlib import Path

ROOT = Path("/workspace") if Path("/workspace/src").exists() else Path.cwd()
sys.path.insert(0, str(ROOT))

import pymupdf  # noqa: E402

from src.evaluation import cached_read, evaluate_file  # noqa: E402
from src.extraction.layout import group_lines, straighten  # noqa: E402
from src.schema import GroundTruth  # noqa: E402
from src.settings import get_settings  # noqa: E402


def lines_of(pdf: Path, page: int) -> list[str]:
    with pymupdf.open(pdf) as doc:
        pw = cached_read(doc, pdf.name, page)
    return [" ".join(w.text for w in line.words) for line in group_lines(straighten(pw))]


def digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


def report(name: str) -> None:
    settings = get_settings()
    path = settings.paths.ground_truth / f"{name}.json"
    gt = GroundTruth.model_validate_json(path.read_text(encoding="utf-8"))
    pdf = settings.paths.raw / gt.file
    r = evaluate_file(path)
    pages = sorted({p for ps in gt.pages.values() for p in ps})
    lines = {p: lines_of(pdf, p) for p in pages}
    print(f"{name}: accuracy {r.accuracy:.1%}, missing {r.count('missing')}, wrong {r.count('wrong')}")
    for f in r.fields:
        if f.outcome not in ("missing", "wrong", "flagged_wrong"):
            continue
        printed = str(abs(round(f.expected / gt.unit_multiplier)))
        found = [f"p{p}: {text[:110]}" for p in pages for text in lines[p] if printed in digits(text)]
        got = "" if f.actual is None else f" got {f.actual:,.0f} raw {f.raw!r}"
        print(f"{f.outcome} {f.key}.{f.period} {printed}{got} | {found[0] if found else 'number not on the pages'}")
    for page, code, label, row in r.log.unmatched if r.log else []:
        print(f"unmatched p{page} code={code!r} row={row!r} label={label[:50]!r}")


def values(folder: str) -> None:
    for path in sorted(Path(folder).glob("*.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        bs = r["statements"]["balance_sheet"]
        keys = ("total_assets", "liabilities", "liabilities_short_term", "equity")
        read = {k: ((bs.get(k) or {}).get("current") or {}).get("value") for k in keys}
        scores = [(m["key"], m["current"]["score"]) for m in r["bankruptcy"]["models"]]
        print(path.name, "Tesseract", r["audit"].get("tesseract_version"), read, scores)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:]
    if args and args[0] == "--pdf":
        for page in args[2:]:
            print(f"page {page}")
            print("\n".join(lines_of(Path(args[1]), int(page))))
    elif args and args[0] == "--values":
        values(args[1])
    else:
        for name in args:
            report(name)
            print()


main()
