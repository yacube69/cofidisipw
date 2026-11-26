"""Compare extraction with the ground truth, field by field (CIPW-32, CIPW-19).

Usage:
    python scripts/evaluate_extraction.py                 # all files in data/ground_truth/
    python scripts/evaluate_extraction.py 26161516_2025   # one file
    python scripts/evaluate_extraction.py --details       # list every wrong, missing and flagged value
    python scripts/evaluate_extraction.py --json out.json # the numbers, the versions and every value that is not right

The numbers can depend on the versions that read the pages (Tesseract, PyMuPDF, OpenCV), so they are printed first
and kept in the JSON. What Cofidis runs is the Docker image: quote its numbers (docs/ocr.md, "Versions"):
    docker compose run --rm fides python scripts/evaluate_extraction.py
CI runs the same in the image on every push; `--min-accuracy` and `--max-silent-errors` make it fail when they drop.

Outcomes per value:
    correct          extracted exactly, not flagged
    flagged_correct  extracted exactly, but flagged for review (costs the analyst a click)
    flagged_wrong    wrong, but flagged for review (caught)
    wrong            wrong and NOT flagged (silent error: the dangerous kind)
    missing          not extracted
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from versions import versions  # noqa: E402

from src.evaluation import FileReport, evaluate_file  # noqa: E402
from src.settings import get_settings  # noqa: E402


def file_row(r: FileReport) -> dict:
    """One file for `--json`: its counts and every value that is not simply right."""
    return {
        "file": r.file,
        "source": "ocr" if "ocr" in r.sources else "text",
        "pages_ok": r.pages_ok,
        "fields": len(r.fields),
        "accuracy": round(r.accuracy, 4),
        **{k: r.count(k) for k in ("correct", "flagged_correct", "flagged_wrong", "wrong", "missing")},
        "not_right": [
            {"key": f.key, "period": f.period, "outcome": f.outcome, "expected": f.expected, "actual": f.actual,
             "raw": f.raw, "page": f.page}
            for f in r.fields
            if f.outcome not in ("correct", "flagged_correct")
        ],  # fmt: skip
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*", help="ground truth names (without .json); default: all")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--no-reread", action="store_true", help="skip the targeted re-read of doubted cells (CIPW-11)")
    parser.add_argument("--json", type=Path, help="also write the numbers, the versions and what is not right")
    parser.add_argument("--min-accuracy", type=float, help="fail below this accuracy, e.g. 0.95")
    parser.add_argument("--max-silent-errors", type=int, help="fail above this many wrong values that are not flagged")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    used = versions()
    print(f"{used['os']}; Tesseract {used['tesseract']}; "
          + ", ".join(f"{k} {v}" for k, v in used["libraries"].items()) + "\n")  # fmt: skip

    gt_dir = get_settings().paths.ground_truth
    paths = [gt_dir / f"{n}.json" for n in args.files] or sorted(
        p for p in gt_dir.glob("*.json") if not p.name.startswith("_")
    )
    total = {"fields": 0, "correct": 0, "wrong": 0, "missing": 0, "flagged_correct": 0, "flagged_wrong": 0}
    print(
        f"{'file':32} {'src':6} {'pages':5} {'fields':>6} {'acc':>6} {'ok':>4} {'flag+':>5} {'flag-':>5} "
        f"{'WRONG':>5} {'miss':>4} {'reread':>13}"
    )
    rereads = {"cells": 0, "changes": 0, "failed_before": 0, "failed_after": 0, "seconds": 0.0}
    rows: list[dict] = []
    for path in paths:
        r = evaluate_file(path, reread_cells=not args.no_reread)
        rows.append(file_row(r))
        rr = r.reread
        if rr is not None:
            for k in ("cells", "failed_before", "failed_after", "seconds"):
                rereads[k] += getattr(rr, k)
            rereads["changes"] += len(rr.changes)
        src = "ocr" if "ocr" in r.sources else "text"
        print(
            f"{r.file:32} {src:6} {'ok' if r.pages_ok else 'BAD':5} {len(r.fields):6d} {r.accuracy:6.1%} "
            f"{r.count('correct'):4d} {r.count('flagged_correct'):5d} {r.count('flagged_wrong'):5d} "
            f"{r.count('wrong'):5d} {r.count('missing'):4d} "
            f"{f'{len(rr.changes)}/{rr.cells} {rr.failed_before}>{rr.failed_after}' if rr else '-':>13}"
        )
        total["fields"] += len(r.fields)
        for k in ("correct", "wrong", "missing", "flagged_correct", "flagged_wrong"):
            total[k] += r.count(k)  # type: ignore[arg-type]
        if args.details:
            for f in r.fields:
                if f.outcome != "correct":
                    print(
                        f"    {f.outcome:16} {f.key}.{f.period}: expected {f.expected:,.0f} got "
                        f"{f.actual if f.actual is None else f'{f.actual:,.0f}'} (raw {f.raw!r}, p{f.page})"
                    )
            if r.log:
                for page, code, label, row in r.log.unmatched:
                    print(f"    unmatched p{page} code={code!r} row={row!r} label={label[:60]!r}")
    failed = False
    if total["fields"]:
        acc = (total["correct"] + total["flagged_correct"]) / total["fields"]
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            report = {"versions": used, "total": {**total, "accuracy": round(acc, 4)}, "files": rows}
            args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(
            f"\nALL: {total['fields']} values, accuracy {acc:.1%}, silent errors {total['wrong']}, "
            f"caught {total['flagged_wrong']}, missing {total['missing']}"
        )
        if not args.no_reread:
            print(
                f"re-read: {rereads['cells']} cells, {rereads['changes']} corrected, failed checks "
                f"{rereads['failed_before']} -> {rereads['failed_after']}, {rereads['seconds']:.0f} s"
            )
        for row in rows:  # what nobody would look at: always named
            for f in row["not_right"]:
                if f["outcome"] == "wrong":
                    print(f"silent error: {row['file']} p{f['page']} {f['key']}.{f['period']}: expected "
                          f"{f['expected']:,.0f}, got {f['actual']:,.0f} (raw {f['raw']!r})")  # fmt: skip
        if args.min_accuracy is not None and acc < args.min_accuracy:
            print(f"FAILED: accuracy {acc:.2%} is below {args.min_accuracy:.2%}")
            failed = True
        if args.max_silent_errors is not None and total["wrong"] > args.max_silent_errors:
            print(f"FAILED: {total['wrong']} silent errors, at most {args.max_silent_errors} allowed")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
