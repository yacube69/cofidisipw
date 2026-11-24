"""What a person has to verify, in the order the review desk of the app leads through it (CIPW-65).

One task is one failed accounting check with the amounts in it, or one amount that no check doubts but the reading
does. A check that failed because of one misread amount names the amount it would hold with: another reading of it,
or one derived from the sum (`derived`). A derived amount was not read on the page: usually it is the printed one,
but when two amounts of a check are misread it is wrong although the check holds, so the app offers it only as a
question. Of several the one that looks most like what OCR read is offered.

`trial` says which checks would hold with the amounts a person has typed, before anything is saved.
"""

from __future__ import annotations

from typing import Any

from rapidfuzz import fuzz

from src.result import Result
from src.schema import FinancialStatements, Period
from src.summary import values
from src.validation.checks import validate
from src.validation.models import CheckResult
from src.validation.review import periods_of


def _check_json(check: CheckResult) -> dict[str, Any]:
    return check.model_dump(mode="json")


def _failed(fs: FinancialStatements) -> dict[tuple[str, str | None], CheckResult]:
    return {(c.name, c.period): c for c in validate(fs).checks if c.severity == "error" and not c.passed}


def trial(result: Result, amounts: list[tuple[str, Period, float | None]]) -> list[dict[str, Any]]:
    """The accounting checks with these amounts (in CZK) instead of the read ones; the result stays as it is."""
    fs = result.statements.model_copy(deep=True)
    for key, period, amount in amounts:
        value = fs.value(key, period)
        if value is not None:
            value.value = amount
    return [_check_json(c) for c in validate(fs).checks if c.severity == "error"]


def _alike(raw: str | None, amount: float, unit: int) -> float:
    """How much an amount looks like the printed text OCR read, by its digits."""
    digits = "".join(c for c in raw or "" if c.isdigit())
    return fuzz.ratio(digits, str(abs(round(amount / unit))))


def _suggestion(fs: FinancialStatements, check: CheckResult, failing: set) -> dict[str, Any] | None:
    """The amount with which this check holds and no other one starts to fail."""
    unit = fs.metadata.unit_multiplier or 1
    best: tuple[tuple, dict[str, Any]] | None = None
    for key in check.fields:
        for period in periods_of(check):
            value = fs.value(key, period)
            if value is None or value.value is None or value.source == "manual":
                continue
            read = value.value
            options = [(c, False) for c in value.candidates] + [(p, True) for p in value.proposals]
            for amount, derived in options:
                if amount == read:
                    continue
                value.value = amount
                after = set(_failed(fs))
                value.value = read
                if (check.name, check.period) in after or not after <= failing:
                    continue
                solved = len(failing) - len(after)
                rank = (not derived, solved, _alike(value.raw, amount, unit))
                if best is None or rank > best[0]:
                    found = {"key": key, "period": period, "value": amount, "solves": solved, "derived": derived}
                    best = (rank, found)
    return best[1] if best else None


def tasks(result: Result) -> list[dict[str, Any]]:
    """The failed checks first, then the single amounts to look at, each in the order of the statement."""
    fs = result.statements.model_copy(deep=True)  # the suggestions are tried on a copy
    failed = _failed(fs)
    levels = {(key, period): level for key, period, _, level in values(result)}
    out: list[dict[str, Any]] = []
    covered: set[tuple[str, str]] = set()
    for check in failed.values():
        cells = [{"key": t.key, "period": t.period} for t in check.terms]
        covered |= {(c["key"], c["period"]) for c in cells}
        if cells and all(levels.get((c["key"], c["period"])) == "manual" for c in cells):
            continue  # every amount was confirmed on the page: the statement itself does not add up
        out.append({
            "id": f"{check.name}|{check.period}",
            "kind": "check",
            "check": _check_json(check),
            "values": cells,
            "suggestion": _suggestion(fs, check, set(failed)),
        })  # fmt: skip
    for (key, period), level in levels.items():
        if level == "review" and (key, period) not in covered:
            out.append({
                "id": f"{key}:{period}",
                "kind": "value",
                "check": None,
                "values": [{"key": key, "period": period}],
                "suggestion": None,
            })  # fmt: skip
    return out
