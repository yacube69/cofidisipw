"""Temporary (CIPW-64): pipeline on a share of the statements without ground truth, one line per file.

    python summary.py <shard> <shards> <out folder>

Nothing was tuned on these files, so they show whether a version reads better in general: values read, values the app
asks to review, failed accounting checks, and whether the models have their inputs.
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path("/workspace") if Path("/workspace/src").exists() else Path.cwd()
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from src.pipeline import run_pipeline  # noqa: E402
from src.result import PipelineOptions  # noqa: E402
from src.settings import get_settings  # noqa: E402

shard, shards = int(sys.argv[1]), int(sys.argv[2])
settings = get_settings()
truth = {json.loads(p.read_text(encoding="utf-8"))["file"]
         for p in settings.paths.ground_truth.glob("[0-9]*.json")}  # fmt: skip
files = [p for p in sorted(settings.paths.raw.glob("*.pdf")) if p.name not in truth]
for pdf in files[shard::shards]:
    start = time.time()
    try:
        r = run_pipeline(pdf, PipelineOptions(skip_report=True))
    except Exception as exc:
        print(f"{pdf.stem[:24]} FAILED {type(exc).__name__}", flush=True)
        continue
    values = [v for items in (r.statements.balance_sheet, r.statements.income_statement) for item in items.values()
              for v in item.values()] if r.statements else []  # fmt: skip
    checks = r.validation.checks if r.validation else []
    failed = sum(1 for c in checks if c.passed is False)
    scores = [m.current.score for m in r.bankruptcy.models] if r.bankruptcy else []
    source = "ocr" if r.statements and "ocr" in r.statements.metadata.extraction_source.values() else "text"
    review = sum(bool(v.needs_review) for v in values)
    scored = sum(x is not None for x in scores)
    seconds = time.time() - start
    print(f"{pdf.stem[:24]} {source} v{len(values)} r{review} c{len(checks)} f{failed} s{scored} {seconds:.0f}s",
          flush=True)
