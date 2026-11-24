"""Temporary (CIPW-64): the same scans read by two Tesseracts in one container, what only one of them finds.

    python compare.py <shard> <shards>

Per file the counts of each (values, hard checks failed, models with a score), then every line of the statements that
only one of them found, with what the other one read at the same place.
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path("/workspace") if Path("/workspace/src").exists() else Path.cwd()
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pymupdf  # noqa: E402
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


def counts(result) -> str:
    values = [v for _, item in items(result) for v in item.values()]
    hard = [c for c in result.validation.checks if c.severity == "error"] if result.validation else []
    scores = [m.current.score for m in result.bankruptcy.models] if result.bankruptcy else []
    return (f"v{len(values)} r{sum(bool(v.needs_review) for v in values)} c{len(hard)} "
            f"f{sum(not c.passed for c in hard)} s{sum(x is not None for x in scores)}")  # fmt: skip


def at(result, page: int, y: float) -> str:
    """The lines another reading has around this height of the page."""
    pw = next((w for w in result.page_words if w.page == page), None)
    if pw is None:
        return "page not read"
    near = [line for line in group_lines(straighten(pw)) if abs(line.cy - y) < 7]
    return " / ".join(" ".join(w.text for w in line.words)[:90] for line in near) or "nothing"


shard, shards = int(sys.argv[1]), int(sys.argv[2])
truth = {json.loads(p.read_text(encoding="utf-8"))["file"] for p in settings.paths.ground_truth.glob("[0-9]*.json")}
scans = []
for pdf in sorted(settings.paths.raw.glob("*.pdf")):
    with pymupdf.open(pdf) as doc:  # a file with a page that is one image
        if any(len(page.get_images()) == 1 and len(page.get_text().strip()) < 3000 for page in doc):
            scans.append(pdf)
print("readers", {name: use(name) for name in READERS})
for pdf in scans[shard::shards]:
    start, results = time.time(), {}
    for reader in READERS:
        use(reader)
        try:
            results[reader] = run_pipeline(pdf, PipelineOptions(skip_report=True))
        except Exception as exc:
            print(pdf.stem[:24], reader, "FAILED", type(exc).__name__, exc)
    if len(results) < 2 or any(r.statements is None for r in results.values()):
        continue
    if not any("ocr" in r.statements.metadata.extraction_source.values() for r in results.values()):
        continue
    mark = "T" if pdf.name in truth else "-"
    print(f"{pdf.stem[:24]} {mark} | " + " | ".join(f"{n} {counts(r)}" for n, r in results.items())
          + f" | {time.time() - start:.0f}s", flush=True)  # fmt: skip
    pages = {n: r.pages for n, r in results.items()}
    if pages["5.5.0"] != pages["5.5.4"]:
        print("   PAGES", pages)
    found = {n: dict(items(r)) for n, r in results.items()}
    shown = 0
    for mine, theirs in (("5.5.0", "5.5.4"), ("5.5.4", "5.5.0")):
        for key, item in found[mine].items():
            if key in found[theirs] or shown >= 10:
                continue
            value = item.values()[0]
            pw = next((w for w in results[mine].page_words if w.page == value.page), None)
            y = (value.bbox.y0 + value.bbox.y1) / 2
            if pw is not None:  # the height on the straightened page
                word = next((w for w in straighten(pw) if abs(w.bbox.x1 - value.bbox.x1) < 6
                             and abs((w.bbox.y0 + w.bbox.y1) / 2 - y) < 12), None)  # fmt: skip
                y = (word.bbox.y0 + word.bbox.y1) / 2 if word else y
            shown += 1
            print(f"   only {mine} {key} p{value.page} {at(results[mine], value.page, y)[:110]!r} "
                  f"|| {at(results[theirs], value.page, y)[:140]!r}")  # fmt: skip
