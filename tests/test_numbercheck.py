"""CIPW-17: the number check of an AI report (src/report/numbercheck.py)."""

from dataclasses import dataclass

import pytest

from src.report.numbercheck import check_numbers, check_report, retry_note, run_with_retry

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


def test_the_change_of_a_ratio_in_percent_is_the_one_of_the_input():
    """CIPW-74: "fell by 20.4 %" for a current ratio of 2.9858 -> 2.3956 is wrong, 19.8 % is in the input."""
    data = {
        **DATA,
        "ratios": [{"key": "current_ratio", "unit": "x", "current": {"value": 2.3956}, "prior": {"value": 2.9858},
                    "change": -0.5902, "change_pct": -19.8}],
    }  # fmt: skip
    assert check_numbers(_report("The current ratio fell by 19.8 % to 2.40."), data)["unverified"] == []
    assert check_numbers(_report("The current ratio fell by 20.4 % to 2.40."), data)["unverified"] == ["20.4"]


def test_an_amount_rounded_as_the_model_reads_it_passes():
    """CIPW-74: the model reads 2 000 000 for cash of 1 998 000; "2.00 million" holds, "1.99 million" does not."""
    data = {**DATA, "key_figures": {"cash": {"current": 524_000.0, "prior": 1_998_000.0, "change_pct": -73.8}}}
    assert check_numbers(_report("Cash of 524 000 CZK (prior year 2.00 million CZK)."), data)["unverified"] == []
    assert check_numbers(_report("Cash of 524 000 CZK (prior year 1.99 million CZK)."), data)["unverified"] == ["1.99"]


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


# ------------------------------------------------------------------------------------------------ CIPW-17: positions


def test_a_flagged_number_has_its_field_and_its_place_in_the_text():
    report = {
        "summary": "Assets 29.46 billion CZK.",
        "risks": ["Fine.", "The equity ratio is 83,4 % of assets."],
        "rating": {"reasoning": "x"},
    }
    result = check_report(report, DATA)
    assert result["passed"] is False and result["status"] == "contains_unverified_numbers"
    (flag,) = result["flagged"]
    assert flag["field"] == "risks[1]" and flag["text"] == "83,4"
    assert report["risks"][1][flag["start"] : flag["end"]] == "83,4"


def test_the_place_of_a_number_printed_with_a_minus_includes_the_minus():
    text = "Equity of -176.52 million CZK."
    (flag,) = check_report(_report(text), DATA)["flagged"]
    assert text[flag["start"] : flag["end"]] == "-176.52"


def test_the_same_wrong_number_twice_is_listed_once_and_flagged_twice():
    result = check_report(_report("The share is 83,4 %.", "Again 83,4 %."), DATA)
    assert result["unverified"] == ["83,4"] and len(result["flagged"]) == 2
    assert result["flagged"][0]["start"] != result["flagged"][1]["start"]


def test_a_correct_report_has_status_ok_and_nothing_flagged():
    result = check_report(_report("Equity is 176.52 million CZK."), DATA)
    assert result["status"] == "ok" and result["flagged"] == [] and result["passed"] is True


def test_check_report_adds_to_check_numbers_and_changes_nothing_in_it():
    report = _report("Equity 176.52 million CZK, equity ratio 83,4 %.")
    full = check_report(report, DATA)
    assert check_numbers(report, DATA) == {key: full[key] for key in ("numbers_found", "unverified", "passed")}


def test_a_report_object_is_checked_like_its_dict():
    class Model:
        def model_dump(self, mode="python"):
            return _report("Equity 190.4 million CZK.")

    assert check_report(Model(), DATA)["unverified"] == ["190.4"]


def test_an_amount_in_thousands_is_what_the_statement_prints():
    # total assets 29 460 000 000 CZK are printed 29 460 000 (tis. Kč); the loss 396 011 000 is 396 011
    assert _unverified("Total assets are 29 460 000.") == []
    assert _unverified("Total assets are 29\u00a0460\u00a0000.") == []
    assert _unverified("Total assets are 29 460 500.") == ["29 460 500"]  # not within a thousand of any figure
    assert _unverified("A loss of 396 011.") == []
    assert _unverified("A profit of 396 011.") == ["396 011"]  # the sign still counts


# ------------------------------------------------------------------------------------------------ CIPW-17: the retry


@dataclass
class FakeRun:
    report: dict | None
    ok: bool = True


def _check(run: FakeRun) -> dict:
    return check_report(run.report, DATA)


def _generator(*runs: FakeRun):
    notes: list[str | None] = []
    queue = list(runs)

    def generate(note: str | None) -> FakeRun:
        notes.append(note)
        return queue.pop(0)

    generate.notes = notes
    return generate


GOOD = _report("Equity is 176.52 million CZK.")
BAD = _report("Equity is 190.4 million CZK.")


def test_a_correct_report_is_not_written_again():
    generate = _generator(FakeRun(GOOD))
    result = run_with_retry(generate, _check)
    assert result.first_try_ok is True and result.retried is False and generate.notes == [None]


def test_a_flagged_report_is_written_once_more_with_a_note():
    bad, good = FakeRun(BAD), FakeRun(GOOD)
    generate = _generator(bad, good)
    result = run_with_retry(generate, _check)
    assert result.run is good and result.first_run is bad and result.check["status"] == "ok"
    assert result.first_try_ok is False and result.retried is True and result.first_unverified == ["190.4"]
    note = generate.notes[1]
    assert note is not None and "190.4" in note and "summary" in note


def test_there_is_only_one_retry():
    generate = _generator(
        FakeRun(_report("Equity 190.4 million.")), FakeRun(_report("Equity 191 million.")), FakeRun(GOOD)
    )
    result = run_with_retry(generate, _check)
    assert len(generate.notes) == 2  # the third answer is never asked for
    assert result.check["status"] == "contains_unverified_numbers" and result.check["unverified"] == ["191"]


def test_the_report_with_fewer_flagged_numbers_stays():
    first = FakeRun(BAD)
    worse = FakeRun(_report("Equity is 190.4 million CZK and the share is 83,4 %."))
    result = run_with_retry(_generator(first, worse), _check)
    assert result.run is first and result.retried is True


def test_a_failed_retry_keeps_the_first_report_flagged():
    first = FakeRun(BAD)
    result = run_with_retry(_generator(first, FakeRun(None, ok=False)), _check)
    assert result.run is first and result.check["passed"] is False and result.retried is True


def test_a_failed_first_call_is_neither_checked_nor_repeated():
    generate = _generator(FakeRun(None, ok=False))
    result = run_with_retry(generate, _check)
    assert result.check is None and result.first_try_ok is None and result.retried is False
    assert len(generate.notes) == 1


def test_the_note_names_the_numbers_and_where_they_are():
    note = retry_note(check_report(_report("Equity 190.4 million, ratio 83,4 %."), DATA))
    assert "190.4" in note and "83,4" in note and "summary" in note and "not in the input data" in note


# ----------------------------------------------------------------------------------------------- CIPW-72: company names


@pytest.mark.parametrize(
    "text",
    [
        "Mondi Štětí a.s. has total assets of 29.46 billion CZK.",
        "Společnost MONDI ŠTĚTÍ, a. s. vykázala celková aktiva 29,46 mld. Kč.",  # case, comma, spaces of the form
        "The company „Mondi Štětí a.s.“ reports equity of 176.52 million CZK.",  # quotes around it
        "Mondi Štětí reports, as any company does.",  # without a legal form: not checked
    ],
)
def test_the_company_name_of_the_input_passes(text):
    result = check_report(_report(text), DATA)
    assert result["names"] == [] and result["status"] == "ok" and result["passed"] is True


def test_a_garbled_company_name_is_flagged_where_it_is():
    """A report on Mistral once had "Morxfi Štětí a.s." for "Mondi Štětí a.s." (CIPW-69)."""
    text = "Morxfi Štětí a.s. has total assets of 29.46 billion CZK."
    result = check_report(_report(text), DATA)
    assert result["names"] == ["Morxfi Štětí a.s."] and result["unverified"] == []
    assert result["passed"] is False and result["status"] == "contains_unverified_names"
    (flag,) = result["flagged"]
    assert flag["kind"] == "name" and flag["field"] == "summary"
    assert text[flag["start"] : flag["end"]] == "Morxfi Štětí a.s." and "29.46" in flag["context"]


def test_a_shortened_name_is_another_company_and_the_sentence_before_is_not_part_of_it():
    result = check_report(_report("Assets are 29.46 billion CZK. Mondi a.s. owns them."), DATA)
    assert result["names"] == ["Mondi a.s."]


def test_another_name_that_the_input_writes_with_its_legal_form_passes():
    text = "Mondi Štětí a.s. belongs to Mondi Group s.r.o."
    assert check_report(_report(text), DATA)["names"] == ["Mondi Group s.r.o."]
    with_owner = {**DATA, "company": {**DATA["company"], "owner": "Mondi Group s.r.o."}}
    assert check_report(_report(text), with_owner)["names"] == []


def test_a_name_in_another_czech_case_is_the_same_name():
    data = {**DATA, "company": {"name": "Česká spořitelna, a.s", "period_end": "2025-12-31"}}  # cut off by the parser
    assert check_report(_report("Výsledek České spořitelny, a.s. byl 176,52 mil. Kč."), data)["names"] == []
    assert check_report(_report("Česká spořitelna a.s. vykázala 176,52 mil. Kč."), data)["names"] == []
    wrong = check_report(_report("Česká spořovna, a.s. vykázala 176,52 mil. Kč."), data)
    assert wrong["names"] == ["Česká spořovna, a.s."]


def test_names_are_not_checked_without_a_company_name():
    data = {**DATA, "company": {"name": None, "period_end": "2025-12-31"}}
    assert check_report(_report("Morxfi Štětí a.s."), data)["names"] == []


def test_se_is_a_legal_form_only_in_capitals():
    assert check_report(_report("Equity se zvýšil, a to na 176,52 mil. Kč."), DATA)["names"] == []
    assert check_report(_report("It belongs to Morxfi Holding SE."), DATA)["names"] == ["Morxfi Holding SE"]


def test_numbers_and_names_are_flagged_in_the_order_of_the_text():
    result = check_report(_report("Equity 190.4 million CZK; Morxfi Štětí a.s."), DATA)
    assert [f["kind"] for f in result["flagged"]] == ["number", "name"]
    assert result["status"] == "contains_unverified_numbers" and result["unverified"] == ["190.4"]


def test_check_numbers_is_about_the_numbers_only():
    assert check_numbers(_report("Morxfi Štětí a.s. has 29.46 billion CZK."), DATA)["passed"] is True


def test_a_wrong_name_is_written_again_with_a_note_that_names_it():
    bad, good = FakeRun(_report("Morxfi Štětí a.s. has equity of 176.52 million CZK.")), FakeRun(GOOD)
    generate = _generator(bad, good)
    result = run_with_retry(generate, _check)
    assert result.run is good and result.retried is True and result.first_unverified == ["Morxfi Štětí a.s."]
    note = generate.notes[1]
    assert "Morxfi Štětí a.s." in note and "company.name" in note and "not in the input data" not in note
