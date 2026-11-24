"""The accounting checks decide which values need review and restore lost minus signs (src/validation/review.py)."""

from src.schema import LineItem, Value
from src.validation.review import validate_and_review
from tests.test_checks import load


def test_a_passing_check_confirms_values_ocr_was_unsure_of():
    fs = load()
    value = fs.balance_sheet["inventories"].current
    value.needs_review, value.ocr_conf = True, 40.0
    report, notes = validate_and_review(fs)
    assert report.passed and notes == []
    assert value.needs_review is False
    assert value.confirmed_by == "Current assets: C.I + C.II + C.III + C.IV = C"


def test_values_of_a_failed_check_need_review():
    fs = load()
    fs.balance_sheet["inventories"].current.value += 9_000_000  # a misread digit
    report, _ = validate_and_review(fs)
    for key in ("current_assets", "inventories", "receivables", "cash"):
        value = fs.balance_sheet[key].current
        assert value.needs_review and value.confirmed_by is None, key
    assert fs.balance_sheet["inventories"].prior.needs_review is False  # the prior year adds up


def test_a_lost_minus_is_restored_when_the_checks_pass_with_it():
    fs = load("26701529_2024")  # a loss in the prior year: −166 before tax
    value = fs.income_statement["profit_before_tax"].prior
    value.value, value.raw = 166_000, "+166"
    report, notes = validate_and_review(fs)
    assert value.value == -166_000 and report.passed
    assert notes == ["profit_before_tax: sign restored: printed '+166', the accounting checks pass with -166,000"]


def test_a_part_at_most_the_whole_confirms_nothing():
    """27587908_2025 in the image: a printed 0 read as "1)". The sum of the section passes within the rounding, and
    "trade receivables ≤ long-term receivables" passes for any number, so the value stays flagged (CIPW-64)."""
    fs = load("27587908_2025")
    fs.balance_sheet["trade_receivables_long_term"] = LineItem(
        key="trade_receivables_long_term", prior=Value(value=0.0, raw="0", page=15, source="ocr")
    )
    value = fs.balance_sheet["receivables_long_term"].prior
    value.value, value.raw, value.source, value.needs_review = 1_000.0, "1)", "ocr", True
    report, _ = validate_and_review(fs)
    assert report.passed  # nothing doubts it
    assert value.needs_review and value.confirmed_by is None  # and nothing proves it


def test_a_correction_takes_the_minus_of_the_others():
    """Both signs of Korekce pass the net check, so a minus OCR lost shows only against the other corrections."""
    fs = load("26915758_2024")
    assert fs.balance_sheet["total_assets"].adjustment.value == -67_141_000
    lost = fs.balance_sheet["total_assets"].adjustment
    lost.value, lost.raw = 67_141_000, "67 141"
    report, notes = validate_and_review(fs)
    assert lost.value == -67_141_000 and report.passed
    note = "sign restored: printed '67 141', the other corrections of the statement are negative"
    assert notes == [f"total_assets: {note}"] and lost.note == note


def test_a_correction_keeps_its_sign_when_the_statement_prints_them_positive_or_it_raises_the_value():
    fs = load("28437098_2022")  # this software prints every correction positive
    before = {k: i.amount("adjustment") for k, i in fs.balance_sheet.items()}
    validate_and_review(fs)
    assert {k: i.amount("adjustment") for k, i in fs.balance_sheet.items()} == before

    fs = load("07880383_2025")  # one correction raises its line (a revaluation), the others are negative
    raised = [k for k, i in fs.balance_sheet.items() if (i.amount("adjustment") or 0) > 0]
    validate_and_review(fs)
    assert len(raised) == 1 and fs.balance_sheet[raised[0]].amount("adjustment") > 0


def test_a_sign_is_not_turned_when_it_does_not_close_the_gap():
    fs = load()
    fs.balance_sheet["equity"].current.value = 7_000_000_000  # a misread digit, not a sign
    report, notes = validate_and_review(fs)
    assert notes == [] and not report.passed
    assert fs.balance_sheet["equity"].current.value == 7_000_000_000


def test_a_rounded_pass_does_not_confirm():
    """Sums may differ by 1 unit for rounding; a last digit read one off would pass the same way."""
    fs = load()
    value = fs.income_statement["profit_after_tax"].current
    value.value += 1000  # 396 012 read for 396 011: still within ±1 tis. Kč of PBT − tax
    value.needs_review = True
    validate_and_review(fs)
    assert value.needs_review
