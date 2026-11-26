"""Statistics of the number check (CIPW-17, for CIPW-19): how many AI reports pass on the first try.

    python scripts/number_check_stats.py [LOG_FOLDER]     # default: settings.paths.logs (outputs/logs)

Reads the JSON-lines logs of the pipeline runs (src/runlog.py) and counts their `number_check` events: one per
AI report (rule-based reports are not checked, so they are not counted).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.runlog import read_log  # noqa: E402


def collect(folder: Path) -> list[dict]:
    events: list[dict] = []
    for path in sorted(folder.glob("*.jsonl")):
        events += [e for e in read_log(path) if e.get("event") == "number_check"]
    return events


def summarize(events: list[dict]) -> dict:
    """Counts and shares. Events without `passed_first_try` (a `recompute`: no model call) are not in the shares."""
    judged = [e for e in events if e.get("passed_first_try") is not None]
    first = sum(1 for e in judged if e["passed_first_try"])
    retried = [e for e in judged if e.get("retried")]
    fixed = sum(1 for e in retried if e.get("final_status") == "ok")
    left = sum(1 for e in judged if e.get("final_status") != "ok")
    n = len(judged)
    return {
        "reports": n,
        "passed_first_try": first,
        "share_passed_first_try": round(first / n, 4) if n else None,
        "retried": len(retried),
        "fixed_by_retry": fixed,
        "still_unverified": left,
        "share_still_unverified": round(left / n, 4) if n else None,
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        folder = Path(args[0])
    else:
        from src.settings import get_settings

        folder = Path(get_settings().paths.logs)
    stats = summarize(collect(folder))
    if not stats["reports"]:
        print(f"No number_check events in {folder}.")
        return 0
    pct = lambda x: f"{x * 100:.1f} %"  # noqa: E731
    print(f"AI reports checked:        {stats['reports']}")
    print(f"passed on the first try:   {stats['passed_first_try']} ({pct(stats['share_passed_first_try'])})")
    print(f"written again once:        {stats['retried']} (of these {stats['fixed_by_retry']} clean afterwards)")
    print(f"still unverified numbers:  {stats['still_unverified']} ({pct(stats['share_still_unverified'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
