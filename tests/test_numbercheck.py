"""CIPW-17: the number check of an AI report (src/report/numbercheck.py)."""

import pytest

from src.report.numbercheck import check_numbers

DATA = {
    "company": {"name": "Mondi Štětí a.s. 2025", "period_end": "2025-12-31"},
    "key_figures": {
        "total_assets": {"current": 29_460_000_000.0, "prior": 28_000_000_000.0, "change_pct": 5.2},
        "equity": {"current": 176_520_000.0, "prior": 150_000_000.0, "change_pct": 17.7},
        "profit_for_period": {"current": -396_011_000.0, "prior": 80_000_000.0, "change_pct": -595.0},
    },
    "ratios": [
        {"key": "current_ratio", "unit": "x", "current": {"value": 1.4083}, "prior": {"value": 1.3}, "change": 0.1083},
        {"key": "debt_ratio", "unit": "%", "current": {"value": 72.9384}, "prior": {"value": 73.4}, "change": -0.4616},
    ],
    "bankruptcy": [{"name": "IN05", "current": {"score": 0.5468, "probability": None}, "prior": {"score": 0.7}}],
}


def _report(*sentences: str, reasoning: str = "x") -> dict:
    return {"summary": " ".join(sentences), "rating": {"reasoning": reasoning}}


def _unverified(text: str, **kwargs) -> list[str]:
    return check_numbers(_report(text), DATA, **kwargs)["unverified"]


@pytest.mark.parametrize(
    "text",
    [
        "Total assets are 29.46 billion CZK.",  # scale: billions
        "Equity is 176.52 million CZK, a score of 0.55 and a current ratio of 1.41.",  # millions, rounding
        "Equity 176 520 000 CZK and 176 520 thousand CZK.",  # in full and in thousands
        "Celková aktiva jsou 29,46 mld. Kč, ukazatel likvidity 1,41, skóre 0,55.",  # Czech comma, mld., decimals
        "At 31 December 2025 and 2024, two of 4 checks.",  # the period's years, small whole numbers
        "IN05 is below 0.55; the debt ratio is 72.9 %, up from 73,4 %.",  # a percentage of the input, as printed
        "The assets grew by 5.2 % and equity by 17,7 %.",  # a change in percent
        "The equity ratio changed by -0.46 percentage points: the debt ratio fell 0.5 %.",  # a change, rounded
        "A loss of 396.01 million CZK and negative profit of -396,01 mil. Kč.",  # the loss as a loss
        "The profit fell by 595.0 % against the prior year.",  # a fall is a negative change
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


def test_an_invented_whole_percentage_is_not_a_small_number():
    # 0 to 60 pass without a % sign (counts, days), a percentage must be one of the input
    assert _unverified("The share is 35 %.") == ["35"]
    assert _unverified("It is 35 percent of revenue.") == ["35"]
    assert _unverified("Seven of 35 checks.") == []  # a count
    assert _unverified("A profit of 35 million CZK.") == ["35"]  # an amount with its word is not a count


def test_a_percentage_is_compared_with_percentages_only():
    # 1.41 is a ratio of the input, not a percentage; 29.46 is a total of assets in billions, not a percentage
    assert _unverified("Current ratio 1.41 %.") == ["1.41"]
    assert _unverified("The score is 0.55 %.") == ["0.55"]
    assert _unverified("The debt ratio is 72.9 %.") == []


def test_an_amount_needs_the_scale_of_its_word():
    assert _unverified("Equity is 176.52 billion CZK.") == ["176.52"]  # millions in the input, not billions
    assert _unverified("Equity is 176.52 million CZK.") == []
    assert _unverified("Equity is 0.18 billion CZK.") == []  # 0.18 billion is 176.52 million at two decimals
    assert _unverified("Equity is 176.52 CZK.") == ["176.52"]  # no scale word: full CZK


def test_a_number_is_not_matched_at_every_scale_of_every_figure():
    # 58.21 million is in no field; at four scales against all fields of the input it used to match something
    assert _unverified("Assets 58.21 million, 29.46 million and 28 thousand CZK.") == ["58.21", "29.46", "28"]


def test_a_loss_is_not_a_profit():
    assert _unverified("A profit of 396.01 million CZK.") == ["396.01"]  # the input has a loss of 396 011 000
    assert _unverified("A loss of 396.01 million CZK.") == []
    assert _unverified("The profit was -396.01 million CZK.") == []
    assert _unverified("Negative profit of 396 011 thousand CZK.") == []


def test_a_loss_is_not_a_profit_the_other_way_round():
    assert _unverified("A loss of 176.52 million CZK in equity.") == ["176.52"]  # equity is positive
    assert _unverified("Equity of -176.52 million CZK.") == ["-176.52"]  # printed with a minus
    assert _unverified("Equity of 176.52 million CZK, after a profit of 80 million CZK.") == []


def test_a_change_without_a_minus_needs_a_word_that_says_it_fell():
    assert _unverified("Revenue is 595.0 % of the prior year.") == ["595.0"]  # nothing says it fell
    assert _unverified("Revenue fell 595.0 %.") == []


def _with_a_fall_of_13_7():
    figure = {"current": 1.0, "prior": 2.0, "change_pct": -13.7}
    return {**DATA, "key_figures": {**DATA["key_figures"], "revenue": figure}}


def test_sign_words_after_the_number_count_too():
    # a fall of 13.7 % in the data: Czech puts the word after the number
    data = _with_a_fall_of_13_7()
    for text in (
        "Revenue fell by 13.7 %.",
        "Revenue was 13.7 % lower.",
        "Tržby byly o 13,7 % nižší.",
        "Tržby byly o 13,7 % menší a náklady vzrostly.",
        "Úbytek tržeb činil 13,7 %.",
        "Revenue was 13.7 % less than last year.",
    ):
        assert check_numbers(_report(text), data)["unverified"] == [], text
    for text in ("Revenue was 13.7 % higher.", "Tržby byly o 13,7 % vyšší.", "Revenue was 13.7 % of the total."):
        assert len(check_numbers(_report(text), data)["unverified"]) == 1, text


def test_a_fall_word_before_the_previous_number_still_counts():
    """Found with the real model (CIPW-46): "assets fell by 0.7 % and revenue by 6.8 %" has one verb for both."""
    data = {**_with_a_fall_of_13_7(), "key_figures": {**_with_a_fall_of_13_7()["key_figures"],
            "total_assets": {"current": 1.0, "prior": 1.007, "change_pct": -0.7}}}
    for text in (
        "Total assets fell by 0.7 % and revenue by 13.7 %.",
        "Celková aktiva se snížila o 0,7 % a tržby o 13,7 % proti předchozímu roku.",
    ):
        assert check_numbers(_report(text), data)["unverified"] == [], text
    # no fall word anywhere in the 40 characters: still wrong
    text = "Assets are 0.7 % of the total and revenue 13.7 % of the prior year."
    assert check_numbers(_report(text), data)["unverified"] == ["0.7", "13.7"]


def test_the_words_after_the_number_stop_at_the_end_of_the_clause():
    data = _with_a_fall_of_13_7()
    assert len(check_numbers(_report("Revenue was 13.7 %, costs were lower."), data)["unverified"]) == 1
    assert len(check_numbers(_report("Revenue was 13.7 %. Costs fell."), data)["unverified"]) == 1


def test_a_loss_word_belongs_to_its_own_clause_and_ends_at_the_profit():
    assert _unverified("Last year a loss, this year a profit of 80 million CZK.") == []  # the prior profit
    assert _unverified("Last year a loss, this year a profit of 29.46 billion CZK.") == []  # a loss in another clause
    assert _unverified("Loss of 29.46 billion CZK.") == ["29.46"]  # the figure is positive in the data
    assert _unverified("Last year a loss of 396.01 million CZK turned into a profit of 80 million CZK.") == []
    assert _unverified("Last year a loss; this year equity of 176.52 million CZK.") == []
    assert _unverified("A loss turned into equity of 176.52 million CZK.") == ["176.52"]  # same clause: still wrong
    assert _unverified("The loss, which is large, is 396.01 million CZK.") == []  # lenient for a negative figure


def test_the_years_around_the_period_come_from_the_company_block():
    assert _unverified("In 2023, 2024 and 2025.") == []
    assert _unverified("In 2019.") == ["2019"]
    assert _unverified("In 2026.") == []  # one year after the period (the next year's statements are filed)
    assert check_numbers(_report("In 2024."), {**DATA, "company": {}})["unverified"] == ["2024"]


def test_the_limits_of_the_settings_may_be_repeated():
    assert _unverified("Worse by more than 20 %.") == ["20"]
    assert _unverified("Worse by more than 20 %.", allowed=[20.0]) == []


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
