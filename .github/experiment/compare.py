"""Temporary (CIPW-64): the same scans read by two Tesseracts in one container, what only one of them finds.

    python compare.py <shard> <shards>

Per scanned statement the counts of each (values, hard checks failed, models with a score), then where they differ in
what the models need, and every line of the statements that only one of them found.
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path("/workspace") if Path("/workspace/src").exists() else Path.cwd()
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pytesseract  # noqa: E402

from src.extraction.layout import group_lines, straighten  # noqa: E402
from src.pipeline import run_pipeline  # noqa: E402
from src.result import PipelineOptions  # noqa: E402
from src.settings import get_settings  # noqa: E402

READERS = {"5.5.0": ("/usr/bin/tesseract", "/usr/lib/x86_64-linux-gnu"),
           "5.5.4": ("/opt/tesseract/bin/tesseract", "/opt/tesseract/lib")}  # fmt: skip
settings = get_settings()


def use(reader: str) -> str:
    cmd, lib = READERS[reader]
    os.environ["LD_LIBRARY_PATH"] = lib
    settings.tesseract.cmd = cmd
    pytesseract.pytesseract.tesseract_cmd = cmd
    return str(pytesseract.get_tesseract_version(cached=False))


def items(result):
    for part in ("balance_sheet", "income_statement"):
        yield from getattr(result.statements, part).items()


def scores(result):
    return [m.current for m in result.bankruptcy.models] if result.bankruptcy else []


def counts(result) -> str:
    values = [v for _, item in items(result) for v in item.values()]
    hard = [c for c in result.validation.checks if c.severity == "error"] if result.validation else []
    scored = sum(s.score is not None for s in scores(result))
    return (f"v{len(values)} r{sum(bool(v.needs_review) for v in values)} c{len(hard)} "
            f"f{sum(not c.passed for c in hard)} s{scored}")  # fmt: skip


def at(result, page: int, y: float) -> str:
    """The lines another reading has around this height of the page."""
    pw = next((w for w in result.page_words if w.page == page), None)
    if pw is None:
        return "page not read"
    near = [line for line in group_lines(straighten(pw)) if abs(line.cy - y) < 7]
    return " / ".join(" ".join(w.text for w in line.words)[:80] for line in near) or "nothing"


def place(result, value) -> float:
    """The height of a value on its straightened page."""
    y = (value.bbox.y0 + value.bbox.y1) / 2
    pw = next((w for w in result.page_words if w.page == value.page), None)
    if pw is None:
        return y
    for word in straighten(pw):
        if abs(word.x1 - value.bbox.x1) < 6 and abs((word.y0 + word.y1) / 2 - y) < 12:
            return (word.y0 + word.y1) / 2
    return y


shard, shards = int(sys.argv[1]), int(sys.argv[2])
truth = {json.loads(p.read_text(encoding="utf-8"))["file"] for p in settings.paths.ground_truth.glob("[0-9]*.json")}
print("readers", {name: use(name) for name in READERS})
for pdf in sorted(settings.paths.raw.glob("*.pdf"))[shard::shards]:
    start, results = time.time(), {}
    for reader in READERS:
        use(reader)
        try:
            results[reader] = run_pipeline(pdf, PipelineOptions(skip_report=True))
        except Exception as exc:
            print(pdf.stem[:24], reader, "FAILED", type(exc).__name__, exc)
            break
        r = results[reader]
        if r.statements is None or "ocr" not in r.statements.metadata.extraction_source.values():
            break  # a text layer: Tesseract reads nothing
    if len(results) < 2 or any(r.statements is None for r in results.values()):
        continue
    mark = "T" if pdf.name in truth else "-"
    print(f"{pdf.stem[:24]} {mark} | " + " | ".join(f"{n} {counts(r)}" for n, r in results.items())
          + f" | {time.time() - start:.0f}s", flush=True)  # fmt: skip
    a, b = results["5.5.0"], results["5.5.4"]
    if a.pages != b.pages:
        print("   PAGES", a.pages, b.pages)
    for x, y in zip(scores(a), scores(b), strict=False):
        if (x.score is None) != (y.score is None):
            print("   SCORE", x.score, "|", y.score, "|", (x.reason or y.reason or "")[:120])
    found = {n: dict(items(r)) for n, r in results.items()}
    shown = 0
    for mine, theirs in (("5.5.0", "5.5.4"), ("5.5.4", "5.5.0")):
        for key, item in found[mine].items():
            other = found[theirs].get(key)
            lost = [p for p in ("current", "prior") if item.amount(p) is not None
                    and (other is None or other.amount(p) is None)]  # fmt: skip
            lost = [p for p in lost if item.amount(p)]  # a printed zero more or less decides nothing
            if not lost or shown >= 8:
                continue
            shown += 1
            value = getattr(item, lost[0])
            y = place(results[mine], value)
            print(f"   only {mine} {key} {'/'.join(lost)} p{value.page} {at(results[mine], value.page, y)[:100]!r} "
                  f"|| {at(results[theirs], value.page, y)[:130]!r}")  # fmt: skip
