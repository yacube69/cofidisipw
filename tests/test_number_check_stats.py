"""CIPW-17: the statistics script reads the `number_check` events of the run logs."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "number_check_stats.py"
_spec = importlib.util.spec_from_file_location("number_check_stats", _SCRIPT)
_stats = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(_stats)  # type: ignore[union-attr]
collect, summarize = _stats.collect, _stats.summarize


def _log(folder: Path, name: str, *events: dict) -> None:
    lines = [json.dumps({"run_id": name, **e}) for e in events]
    (folder / f"{name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_share_of_reports_passing_on_the_first_try(tmp_path: Path) -> None:
    ok = {"event": "number_check", "passed_first_try": True, "retried": False, "final_status": "ok"}
    fixed = {"event": "number_check", "passed_first_try": False, "retried": True, "final_status": "ok"}
    bad = {
        "event": "number_check",
        "passed_first_try": False,
        "retried": True,
        "final_status": "contains_unverified_numbers",
    }
    recomputed = {"event": "number_check", "passed_first_try": None, "retried": False, "final_status": "ok"}
    _log(tmp_path, "a", {"event": "run_start"}, ok, {"event": "run_end"})
    _log(tmp_path, "b", ok, fixed)
    _log(tmp_path, "c", bad, recomputed)
    stats = summarize(collect(tmp_path))
    assert stats["reports"] == 4  # the recomputed one has no first try
    assert stats["passed_first_try"] == 2 and stats["share_passed_first_try"] == 0.5
    assert stats["retried"] == 2 and stats["fixed_by_retry"] == 1
    assert stats["still_unverified"] == 1 and stats["share_still_unverified"] == 0.25


def test_no_events_no_division_by_zero(tmp_path: Path) -> None:
    stats = summarize(collect(tmp_path))
    assert stats["reports"] == 0 and stats["share_passed_first_try"] is None
