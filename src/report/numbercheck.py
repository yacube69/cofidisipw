"""Number check of an AI report (CIPW-17): every number the model wrote must be in the data it was given.

The model reads the assessment input (`src/report/inputs.py`) and writes sentences with numbers in them. A number
that is in no field of the input is a number the model made up or miscalculated, and an analyst must not trust it.
This check runs after the report, with no model: it reads the numbers of the report's text (not of the rating
criteria, which the code writes) and looks each one up among the numbers of the input.

A number matches when it equals a number of the input as printed: with the decimals it has (`0.55` matches 0.5468,
`58.2 million` matches 58 213 040) and in the scales the report prints amounts in (full, thousand, million,
billion; Czech `mil.`, `mld.`). Small whole numbers (0 to 60: counts, days, the day of a date) and the years
around the period are always allowed. The check says what it found; it never changes the report.
"""

from __future__ import annotations

import re
from typing import Any

from src.report.generate import _NUMBER

SCALES = (1.0, 1e3, 1e6, 1e9)  # CZK amounts in full, thousands (rule-based text), millions, billions (`tables.amount`)
SMALL_WHOLE = range(0, 61)  # counts of ratios, days of a date, "3 of 4 checks": not data of the input


def _numbers(obj: Any, out: set[float]) -> None:
    """Every number of the input: numeric values and the digits inside its texts (names, dates, periods)."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(abs(float(obj)))
    elif isinstance(obj, dict):
        for value in obj.values():
            _numbers(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _numbers(value, out)
    elif isinstance(obj, str):
        out.update(float(m) for m in re.findall(r"\d+(?:\.\d+)?", obj))


def _texts(report: dict[str, Any]) -> list[str]:
    """What the model writes: the summary, the lists, the data quality note. Not the recommendation (code)."""
    rating = report.get("rating") or {}
    return [
        report.get("summary") or "",
        *(report.get("strengths") or []),
        *(report.get("risks") or []),
        *(report.get("red_flags") or []),
        rating.get("reasoning") or "",
        report.get("data_quality_note") or "",
    ]


def _parse(token: str) -> tuple[float, int] | None:
    """(value, printed decimals) of a number as the report prints it; None for what is not a number."""
    clean = token.replace(" ", "").replace(" ", "").replace(" ", "").replace("−", "-").replace(",", ".")
    try:
        value = abs(float(clean))
    except ValueError:
        return None
    return value, len(clean.split(".")[1]) if "." in clean else 0


def check_numbers(report: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """`{"numbers_found": n, "unverified": [numbers as printed], "passed": bool}` for a report and its input."""
    known: set[float] = set()
    _numbers(data, known)
    known.update(float(n) for n in SMALL_WHOLE)
    period = data.get("period_end") or ""
    year = int(period[:4]) if period[:4].isdigit() else None
    if year:
        known.update(float(y) for y in range(year - 3, year + 2))

    found, unverified = 0, []
    for text in _texts(report):
        for match in _NUMBER.finditer(text):
            token = match.group(0).strip()
            parsed = _parse(token)
            if parsed is None:
                continue
            found += 1
            value, decimals = parsed
            half = 0.5 * 10 ** (-decimals)
            if not any(abs(value * scale - n) <= half * scale * 1.001 + 1e-9 for scale in SCALES for n in known):
                if token not in unverified:
                    unverified.append(token)
    return {"numbers_found": found, "unverified": unverified, "passed": not unverified}
