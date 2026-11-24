"""One result in a few numbers, for the list of statements in the app (CIPW-65).

`confidence` is the rule of the app (web/src/lib/values.ts): what a person should look at. The list counts the values
to verify with it, so the list, the case file and the review desk name the same number (tests/test_summary.py).
"""

from __future__ import annotations

from typing import Any, Literal

from src.ratios.bankruptcy import MODELS
from src.result import Result
from src.schema import Value
from src.validation.review import periods_of

Confidence = Literal["high", "check", "review", "manual"]
HIGH_CONF, LOW_CONF = 90, 75  # OCR confidence: 90 and more is clean, below 75 is poor


def model_limits() -> dict[str, dict[str, Any]]:
    """Where the zones of each bankruptcy model end, for the charts of the app."""
    return {
        m.key: {"distress": m.distress, "safe": m.safe, "higher_is_safer": m.higher_is_safer} for m in MODELS
    }


def confidence(value: Value, in_failed_check: bool) -> Confidence:
    if value.source == "manual":
        return "manual"
    if in_failed_check:
        return "review"
    if value.confirmed_by:  # a sum that adds up confirms its numbers, however unsure OCR was of the digits
        return "high"
    if value.needs_review or (value.ocr_conf is not None and value.ocr_conf < LOW_CONF):
        return "review"
    return "high" if value.ocr_conf is None or value.ocr_conf >= HIGH_CONF else "check"


def failed_values(result: Result) -> set[tuple[str, str]]:
    """(line, period) of every amount in a failed accounting check."""
    checks = result.validation.errors if result.validation else []
    return {(key, period) for check in checks for key in check.fields for period in periods_of(check)}


def values(result: Result):
    """(line, period, value, confidence) of every amount read."""
    failed = failed_values(result)
    for part in (result.statements.balance_sheet, result.statements.income_statement):
        for key, item in part.items():
            for period in ("gross", "adjustment", "current", "prior"):
                value = getattr(item, period)
                if value is not None:
                    yield key, period, value, confidence(value, (key, period) in failed)


def summarise(result: Result) -> dict[str, Any]:
    meta = result.statements.metadata
    levels = [level for _, _, _, level in values(result)]
    checks = [c for c in result.validation.checks if c.severity == "error"] if result.validation else []
    report = result.report or {}
    limits = model_limits()
    return {
        "company": result.display_name,
        "ico": meta.ico,
        "industry": result.company.nace_name if result.company else None,
        "period_end": meta.period_end.isoformat() if meta.period_end else None,
        "scope": meta.scope,
        "consolidation": result.consolidation,
        "source": "ocr" if "ocr" in meta.extraction_source.values() else "text_layer",
        "rating": (report.get("rating") or {}).get("value"),
        "report_source": report.get("source"),
        "models": [
            {"key": m.key, "name": m.name, "score": m.current.score, "zone": m.current.zone, "flag": m.current.flag,
             **limits[m.key]}
            for m in (result.bankruptcy.models if result.bankruptcy else [])
            if m.key in limits  # a model Fides no longer computes has no zones to draw
        ],
        "values": len(levels),
        "to_verify": levels.count("review"),
        "verified_by_hand": levels.count("manual"),
        "checks": len(checks),
        "failed": sum(not c.passed for c in checks),
        "error": result.errors[0].splitlines()[0] if result.errors else None,
    }
