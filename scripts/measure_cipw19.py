"""CIPW-19 supplementary measurements for the Fides reference Docker image.

Read-only source data. Writes outputs/cipw19/metrics.json, metrics.csv and evidence/*.png.
No vision/AI API calls. Optional --full-pipeline additionally times the deterministic
pipeline (without the AI report and with FIDES_OFFLINE=true to disable network lookups).
Run from the repository root with the reference Docker image (Tesseract 5.5.4):

    docker compose build
    docker compose run --rm fides python scripts/measure_cipw19.py
    docker compose run --rm fides python scripts/measure_cipw19.py --full-pipeline

Evidence PNGs are full pages for internal review only. Before sharing or presenting,
inspect them and crop or redact any names, signatures and other unnecessary personal data.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from versions import versions  # noqa: E402

import src.evaluation as ev  # noqa: E402
from src.extraction.parser import ParseLog  # noqa: E402
from src.extraction.reread import reread  # noqa: E402
from src.schema import GroundTruth  # noqa: E402
from src.settings import get_settings  # noqa: E402
from src.validation.review import validate_and_review  # noqa: E402
from src.version import git_info  # noqa: E402


def hard_counts(report):
    checks = [c for c in report.checks if c.severity == "error"]
    return len(checks), sum(not c.passed for c in checks)


def render_pages(pdf, page_numbers, evidence, tag):
    for page_number in sorted(set(page_numbers)):
        if 1 <= page_number <= len(pdf):
            target = evidence / f"{tag}_p{page_number}.png"
            pdf[page_number - 1].get_pixmap(dpi=180, alpha=False).save(str(target))


def summarize(rows):
    """Aggregate counts first so every financial value has equal weight."""
    def total(key):
        return sum(row[key] for row in rows if row[key] is not None)

    def ratio(n, d):
        return n / d if d else None

    fields = total("fields")
    pipeline_times = [row["pipeline_no_ai_seconds"] for row in rows if row["pipeline_exit_code"] == 0]
    return {
        "files": len(rows),
        "fields": fields,
        "values_found": total("values_found"),
        "value_found_share": ratio(total("values_found"), fields),
        "correct_after": total("correct_after"),
        "accuracy_after": ratio(total("correct_after"), fields),
        "accuracy_before": ratio(total("correct_before"), fields),
        "silent_wrong": total("silent_wrong"),
        "flagged_wrong": total("flagged_wrong"),
        "missing": total("missing"),
        "missing_zeros": total("missing_zeros"),
        "checks_before": total("checks_before"),
        "failed_before": total("failed_before"),
        "checks_after": total("checks_after"),
        "failed_after": total("failed_after"),
        "validation_pass_rate_before": ratio(
            total("checks_before") - total("failed_before"), total("checks_before")
        ),
        "validation_pass_rate_after": ratio(total("checks_after") - total("failed_after"), total("checks_after")),
        "ocr_mean_word_confidence": ratio(total("ocr_confidence_sum"), total("ocr_confidence_count")),
        "ocr_word_count": total("ocr_confidence_count"),
        "extraction_validation_mean_seconds": ratio(total("extraction_validation_seconds"), len(rows)),
        "pipeline_no_ai_mean_seconds": ratio(sum(pipeline_times), len(pipeline_times)),
        "pipeline_successful_files": len(pipeline_times),
        "value_found_definition": "Share of non-null ground truth values found, including incorrect readings.",
        "grouping_definition": "Field-weighted counts; source and scope are separate breakdowns.",
        "pipeline_timing_definition": (
            "fresh CLI invocation, includes startup, no AI or ARES lookup (FIDES_OFFLINE=true); "
            "timings depend on hardware and cache"
        ),
    }


def grouped_summary(rows, key):
    """Keep the source and statement-format breakdowns separate."""
    groups = {}
    for row in rows:
        group = row[key] or "unknown"
        groups.setdefault(group, []).append(row)
    return {group: summarize(items) for group, items in sorted(groups.items())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full-pipeline", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    out = settings.paths.outputs / "cipw19"
    evidence = out / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    used = versions()
    print("Versions:", json.dumps(used, default=str), flush=True)
    commit = git_info()["commit"]
    results, errors = [], []
    gt_paths = sorted(p for p in settings.paths.ground_truth.glob("*.json") if not p.name.startswith("_"))
    original_cache = ev.CACHE
    for path in gt_paths:
        try:
            gt = GroundTruth.model_validate_json(path.read_text(encoding="utf-8"))
            file = settings.paths.raw / gt.file
            log = ParseLog()
            with tempfile.TemporaryDirectory() as tmp:
                ev.CACHE = Path(tmp)
                started = time.perf_counter()
                fs, pages = ev.extract(file, log=log)
                before, _ = validate_and_review(fs)
                btotal, bfailed = hard_counts(before)
                before_fields = ev.compare(gt, fs)
                with pymupdf.open(file) as pdf:
                    rr = reread(pdf, fs, before, settings.reread.dpi)
                    after, _ = validate_and_review(fs)
                    extraction_seconds = time.perf_counter() - started
                    atotal, afailed = hard_counts(after)
                    fields = ev.compare(gt, fs)
                    # Read cached PageWords: the same first-pass words used by the parser.
                    page_numbers = sorted({p for ps in pages.values() for p in ps})
                    reads = [ev.cached_read(pdf, file.name, p) for p in page_numbers]
                    ocr = [pw for pw in reads if pw.source == "ocr"]
                    confidences = [w.conf for pw in ocr for w in pw.words if w.conf is not None]
                    # Full-page evidence, not a claim that every issue is visible on every exported page.
                    if path.stem == "26161516_2025":
                        render_pages(pdf, [22], evidence, path.stem)
                    if path.stem == "26915758_2024":
                        render_pages(pdf, gt.pages.get("balance_sheet", []), evidence, path.stem)
                    if path.stem == "25702556_2025":
                        render_pages(pdf, [62, 63, 64], evidence, path.stem)
                    if path.stem == "47114983_2024":
                        missing_zeros = [f for f in fields if f.outcome == "missing" and f.expected == 0]
                        for field in missing_zeros:
                            render_pages(pdf, [field.page] if field.page else gt.pages.get(field.statement, []),
                                         evidence, path.stem + "_missing_zero")
                row = {
                    "file": gt.file, "scope": getattr(gt.scope, "value", gt.scope),
                    "source": "ocr" if ocr else "text",
                    "fields": len(fields),
                    "values_found": sum(f.actual is not None for f in fields),
                    "value_found_share": (
                        sum(f.actual is not None for f in fields) / len(fields) if fields else None
                    ),
                    "correct_before": sum(f.correct for f in before_fields),
                    "correct_after": sum(f.correct for f in fields),
                    "silent_wrong": sum(f.outcome == "wrong" for f in fields),
                    "flagged_wrong": sum(f.outcome == "flagged_wrong" for f in fields),
                    "missing": sum(f.outcome == "missing" for f in fields),
                    "missing_zeros": sum(f.outcome == "missing" and f.expected == 0 for f in fields),
                    "checks_before": btotal, "failed_before": bfailed,
                    "checks_after": atotal, "failed_after": afailed,
                    "ocr_pages": len(ocr), "ocr_confidence_count": len(confidences),
                    "ocr_confidence_sum": sum(confidences),
                    "ocr_mean_confidence": sum(confidences) / len(confidences) if confidences else None,
                    "extraction_validation_seconds": round(extraction_seconds, 3),
                    "reread_seconds": rr.seconds,
                    "pipeline_no_ai_seconds": None, "pipeline_exit_code": None,
                    "pipeline_note": None,
                }
                if args.full_pipeline:
                    started = time.perf_counter()
                    result = subprocess.run(
                        [sys.executable, "-m", "src.pipeline", str(file),
                         "--out", str(out / "pipeline"), "--skip-report"],
                        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                        env={**os.environ, "FIDES_OFFLINE": "true"}, check=False,
                    )
                    row["pipeline_no_ai_seconds"] = round(time.perf_counter() - started, 3)
                    row["pipeline_exit_code"] = result.returncode
                    row["pipeline_note"] = (result.stdout + result.stderr)[-1500:]
                results.append(row)
                print(f"{path.stem}: {row['correct_after']}/{row['fields']} fields, "
                      f"checks {bfailed}/{btotal} -> {afailed}/{atotal}, "
                      f"{extraction_seconds:.1f}s extraction/validation", flush=True)
        except Exception as exc:
            errors.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"})
            print(f"ERROR {path.name}: {exc}", flush=True)
        finally:
            ev.CACHE = original_cache

    summary = summarize(results)
    summary.update({
        "files_requested": len(gt_paths),
        "files_completed": len(results),
        "by_source": grouped_summary(results, "source"),
        "by_scope": grouped_summary(results, "scope"),
    })
    payload = {"versions": used, "git_commit_if_available": commit, "summary": summary,
               "files": results, "errors": errors}
    (out / "metrics.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    if results:
        with (out / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
    print(json.dumps(summary, indent=2), flush=True)
    print(f"Saved results and source-page PNGs: {out}", flush=True)
    print("Inspect and crop/redact evidence PNGs before sharing them or using them in slides.", flush=True)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
