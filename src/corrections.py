"""Values a person confirms or corrects in the app (CIPW-42).

A value to review is looked at on the page and then either confirmed (the reading is right) or corrected (the right
amount typed, or one of the other readings picked). Either way it becomes `source: "manual"`: it is no longer flagged
for review, the checks never turn its sign, and a failed check no longer makes a ratio unreliable through it
(src/validation/review.py, src/ratios/engine.py). Every change is kept in `Result.audit.corrections`, and the
checks, ratios, bankruptcy models, traffic lights and the assessment are computed again (`recompute`): a changed
amount gives the rule-based assessment, a confirmed one keeps the AI report while its rating and recommendation hold.
"""

from __future__ import annotations

import re

from src.integrations.ares import lookup, valid_ico
from src.pipeline import company_warnings, recompute
from src.result import Correction, IcoEntry, Result, StageRun
from src.schema import Period
from src.settings import Settings, get_settings

CONFIRMED_BY = "a person in the app"


class NoSuchValue(KeyError):
    """The statement has no amount for this line and period."""


def correct(
    result: Result,
    key: str,
    period: Period,
    value: float | None,
    reason: str | None = None,
    by: str | None = None,
    settings: Settings | None = None,
) -> Result:
    """A copy of the result with this amount (in CZK) confirmed or corrected by hand, everything after the reading
    computed again. The same amount as before confirms it."""
    if result.audit is None:
        raise ValueError("a result without its audit block cannot record a correction")
    fixed = result.model_copy(deep=True)
    target = fixed.statements.value(key, period)
    if target is None:
        raise NoSuchValue(f"The statement has no {period} amount for {key!r}")
    old = target.value
    confirmed = old == value
    fixed.audit.corrections.append(  # type: ignore[union-attr]
        Correction(key=key, period=period, old=old, new=value, by=by,
                   reason=reason or ("confirmed" if confirmed else "corrected"))  # fmt: skip
    )
    target.value = value
    target.source = "manual"
    target.needs_review = False
    target.confirmed_by = CONFIRMED_BY
    target.note = "confirmed by hand" if confirmed else f"corrected by hand, read as {target.raw or old!r}"
    return recompute(fixed, settings, keep_report=confirmed)  # a confirmed value keeps the AI report


def enter_ico(result: Result, ico: str, by: str | None = None, settings: Settings | None = None) -> Result:
    """A copy of the result with the IČO entered by hand (CIPW-76), when the PDF gave none or one ARES does not
    know: the company from ARES with its industry, then everything after the reading computed again, the industry
    benchmarks with it. The assessment becomes the rule-based one, as after a corrected amount. Kept in
    `Result.audit.ico_entries`. Raises ValueError for anything but 8 digits with a valid check digit."""
    if result.audit is None:
        raise ValueError("a result without its audit block cannot record an IČO")
    ico = re.sub(r"\s", "", ico)
    if not re.fullmatch(r"\d{8}", ico):
        raise ValueError("An IČO has 8 digits")
    if not valid_ico(ico):
        raise ValueError(f"IČO {ico} has a wrong check digit")
    settings = settings or get_settings()
    fixed = result.model_copy(deep=True)
    meta = fixed.statements.metadata
    fixed.audit.ico_entries.append(IcoEntry(old=meta.ico, new=ico, by=by))  # type: ignore[union-attr]
    meta.ico = ico
    fixed.company, note = lookup(ico, settings)
    fixed.warnings = [w for w in fixed.warnings if not w.startswith("company: ")] + company_warnings(fixed, note)
    run = StageRun(stage="company", status="ok", note=f"IČO entered by hand; {note}")
    stages = [s.stage for s in fixed.stages]
    if "company" in stages:
        fixed.stages[stages.index("company")] = run
    else:
        fixed.stages.append(run)
    return recompute(fixed, settings)
