"""CIPW-17: the number check of an AI report (src/report/numbercheck.py)."""

import pytest

from src.report.numbercheck import check_numbers

DATA = {
    "period_end": "2025-12-31",
    "key_figures": {"total_assets": {"current": 29_460_000_000.0}, "equity": {"current": 176_520_000.0}},
    "ratios": [{"key": "current_ratio", "current": {"value": 1.4083}}],
    "bankruptcy": [{"name": "IN05", "current": {"score": 0.5468}}],
    "company": "Mondi Štětí a.s. 2025",
}


def _report(*sentences: str, reasoning: str = "x") -> dict:
    return {"summary": " ".join(sentences), "rating": {"reasoning": reasoning}}


@pytest.mark.parametrize(
    "text",
    [
        "Total assets are 29.46 billion CZK.",  # scale: billions
        "Equity is 176.52 million CZK, a score of 0.55 and a current ratio of 1.41.",  # millions, rounding
        "Equity 176 520 000 CZK and 176 520 thousand CZK.",  # in full and in thousands
        "Celková aktiva jsou 29,46 mld. Kč, ukazatel likvidity 1,41, skóre 0,55.",  # Czech comma, mld., decimals
        "At 31 December 2025 and 2024, two of 4 checks.",  # the period's years, small whole numbers
        "IN05 and Altman Z′ are below 0.01.",  # the name's digits are in the data; 0.01 is a bound as printed
    ],
)
def test_numbers_that_are_in_the_data_pass(text):
    result = check_numbers(_report(text), DATA)
    assert result == {"numbers_found": result["numbers_found"], "unverified": [], "passed": True}
    assert result["numbers_found"] >= 1


def test_a_number_that_is_not_in_the_data_is_listed_as_printed():
    result = check_numbers(_report("Assets 29.46 billion, equity ratio 83,4 % and a loss of 12 345 million."), DATA)
    assert result["passed"] is False and result["unverified"] == ["83,4", "12 345"]


def test_precision_is_the_one_the_report_prints():
    assert check_numbers(_report("Current ratio 1.41."), DATA)["passed"]
    assert not check_numbers(_report("Current ratio 1.42."), DATA)["passed"]  # a rounding that does not hold
    assert check_numbers(_report("Current ratio 1.4083."), DATA)["passed"]  # as many decimals as the data has


def test_every_text_field_is_read_but_not_the_recommendation():
    report = {
        "summary": "a",
        "strengths": ["7777 is a strength"],
        "risks": ["8888 risk"],
        "red_flags": ["9999 flag"],
        "rating": {"reasoning": "6666 reasoning"},
        "data_quality_note": "5555 note",
        "recommendation": {"criteria": ["4444 written by the code"]},
    }
    assert check_numbers(report, DATA)["unverified"] == ["7777", "8888", "9999", "6666", "5555"]


def test_a_report_without_numbers_has_nothing_unverified():
    assert check_numbers({"summary": "Fine."}, DATA) == {"numbers_found": 0, "unverified": [], "passed": True}
