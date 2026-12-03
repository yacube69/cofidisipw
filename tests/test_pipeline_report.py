"""CIPW-24: the whole flow from PDF to report, with a fake language model (no network, no cost)."""

import json
from pathlib import Path

import pytest

from src import pipeline
from src.corrections import correct
from src.pipeline import main, recompute, run_pipeline
from src.report import generate
from src.result import PipelineOptions
from tests.synthetic import make_digital_pdf
from tests.test_report import FakeAsk

ROOT = Path(__file__).resolve().parents[1]
RAW, TRUTH = ROOT / "data/raw", ROOT / "data/ground_truth"
SAMPLES = [  # (file, how it is read): a digital text layer and a scan read by OCR
    pytest.param("09840141_2025", "text layer", id="digital"),
    pytest.param("26210967_2025", "OCR", id="scan"),
]


def _answer(summary: str = "Short.", strength: str = "Solid.") -> dict:
    return {
        "language": "en",
        "summary": summary,
        "strengths": [strength],
        "risks": [],
        "red_flags": [],
        "rating": {"value": "low", "reasoning": "x"},
        "data_quality_note": "No problems found.",
    }


@pytest.fixture
def tiny_pdf(tmp_path: Path) -> Path:
    return make_digital_pdf(tmp_path / "12345679_2025_statement.pdf")


def _connect(monkeypatch, settings, ask) -> None:
    """The pipeline reads `llm_settings` and asks `ask` instead of the network."""
    monkeypatch.setattr("src.pipeline.get_settings", lambda: settings)
    monkeypatch.setattr(generate, "default_ask", lambda s, spent=0.0: ask)


@pytest.mark.skipif(not (RAW / "09840141_2025_statement.pdf").exists(), reason="sample statements not available")
@pytest.mark.parametrize(("name", "reading"), SAMPLES)
def test_a_ground_truth_pdf_goes_through_every_stage_to_a_checked_report(name, reading, monkeypatch, llm_settings):
    """The ticket's integration test: one digital file and one scan, from the PDF to the AI report and its check."""
    llm_settings.report.language = "en"
    truth = json.loads((TRUTH / f"{name}.json").read_text(encoding="utf-8"))
    mult = truth["unit_multiplier"]
    total = truth["balance_sheet"]["total_assets"]["current"] * mult
    equity = truth["balance_sheet"]["equity"]["current"] * mult
    answer = _answer(f"Total assets are {total / 1e6:.2f} million CZK.", f"Equity is {equity / 1e6:.2f} million CZK.")
    ask = FakeAsk(answer, tokens=(1500, 400), cost=0.003)
    _connect(monkeypatch, llm_settings, ask)

    result = run_pipeline(RAW / f"{name}_statement.pdf")

    assert result.errors == [] and not result.failed and result.stubbed_stages == []
    assert {s.stage: s.status for s in result.stages} == {
        **{s.stage: "ok" for s in result.stages if s.stage != "reread"},
        "reread": result.stages[5].status,  # a clean digital file has nothing to re-read
    }
    assert result.statements.get("total_assets") == total  # the numbers of the ground truth
    assert result.statements.get("equity") == equity
    assert result.report["source"] == "llm" and result.report["mock"] is False
    assert result.report["rating"]["reasoning"] != "x"  # the reasoning is the rules', not the model's
    assert result.number_check["passed"] and result.number_check["unverified"] == []
    assert (result.llm_usage.input_tokens, result.llm_usage.output_tokens) == (1500, 400)
    assert result.llm_usage.cost_usd == pytest.approx(0.003)
    assert result.audit.model == llm_settings.llm.model and result.audit.prompt_version
    assert len(ask.calls) == 1  # English: one call


def test_a_czech_report_is_written_in_english_and_translated(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "cs"
    ask = FakeAsk(_answer("Short."), tokens=(1000, 200), cost=0.001)
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 2 and "cs" in ask.calls[1][0].lower()
    assert result.report["source"] == "llm" and result.report["language"] == "cs"
    assert result.llm_usage.input_tokens == 2000 and result.llm_usage.cost_usd == pytest.approx(0.002)


def test_an_invented_number_is_reported_by_the_check(tiny_pdf, monkeypatch, llm_settings):
    _connect(monkeypatch, llm_settings, FakeAsk(_answer("Equity ratio is 83.4 % and assets 987.65 billion CZK.")))
    llm_settings.report.language = "en"
    result = run_pipeline(tiny_pdf)
    assert result.number_check["passed"] is False
    assert {"83.4", "987.65"} <= set(result.number_check["unverified"])
    assert any(w.startswith("check_numbers: not in the data") for w in result.warnings)
    assert {s.stage: s.status for s in result.stages}["check_numbers"] == "ok"


def test_a_correct_report_is_written_once(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "en"
    ask = FakeAsk(_answer("Short."))
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 1 and "correction_request" not in str(ask.calls[0])
    check = result.number_check
    assert check["passed"] and check["status"] == "ok" and check["flagged"] == []
    assert check["passed_first_try"] is True and check["retried"] is False


def test_an_invented_number_makes_the_report_be_written_again_once(tiny_pdf, monkeypatch, llm_settings):
    """CIPW-17: the second call carries a note naming the number; the corrected report is the one that stays."""
    llm_settings.report.language = "en"
    ask = _Sequence(_answer("Equity ratio is 83.4 %."), _answer("Short."), cost=0.01)
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 2
    assert "correction_request" not in str(ask.calls[0])
    assert "correction_request" in str(ask.calls[1]) and "83.4" in str(ask.calls[1])
    assert result.report["summary"] == "Short."
    check = result.number_check
    assert check["passed"] and check["status"] == "ok"
    assert check["passed_first_try"] is False and check["retried"] is True and check["first_unverified"] == ["83.4"]
    assert result.llm_usage.cost_usd == pytest.approx(0.02)  # both calls were paid
    assert any(w.startswith("check_numbers: not in the data (83.4)") for w in result.warnings)


def test_numbers_that_stay_wrong_after_the_retry_are_marked_with_their_place(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "en"
    ask = _Sequence(_answer("Equity ratio is 83.4 %."), _answer("Equity ratio is 84.1 %."), cost=0.01)
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 2  # never a third
    check = result.number_check
    assert check["passed"] is False and check["status"] == "contains_unverified_numbers"
    assert check["unverified"] == ["84.1"] and check["passed_first_try"] is False and check["retried"] is True
    (flag,) = check["flagged"]
    assert flag["field"] == "summary" and result.report["summary"][flag["start"] : flag["end"]] == "84.1"


def test_a_wrong_company_name_makes_the_report_be_written_again_and_is_marked_if_it_stays(
    tiny_pdf, monkeypatch, llm_settings
):
    """CIPW-72: a report on Mistral once had "Morxfi Štětí a.s." for "Mondi Štětí a.s."."""
    llm_settings.report.language = "en"
    ask = _Sequence(_answer("Testovací firma s.r.o. is small."), cost=0.01)
    _connect(monkeypatch, llm_settings, ask)
    assert run_pipeline(tiny_pdf).number_check["status"] == "ok"  # the name of the statement

    ask = _Sequence(_answer("Testovaci forma s.r.o. is small."), _answer("Testovací firma s.r.o. is small."), cost=0.01)
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 2 and "Testovaci forma s.r.o." in str(ask.calls[1]) and "company.name" in str(ask.calls[1])
    check = result.number_check
    assert check["passed"] and check["retried"] and check["first_unverified"] == ["Testovaci forma s.r.o."]

    ask = _Sequence(_answer("Testovaci forma s.r.o. is small."), _answer("Testovaci forma s.r.o. is small."), cost=0.01)
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    check = result.number_check
    assert check["passed"] is False and check["status"] == "contains_unverified_names"
    assert check["names"] == ["Testovaci forma s.r.o."] and check["unverified"] == []
    assert "check_numbers: not the company of the statement: Testovaci forma s.r.o." in result.warnings


def test_the_retry_counts_against_the_cost_cap_of_the_report(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.llm.max_cost_usd = 0.50
    llm_settings.report.language = "en"
    ask = FakeAsk(_answer("Equity ratio is 83.4 %."), cost=0.60)  # above the cap with the first call alone
    monkeypatch.setattr("src.pipeline.get_settings", lambda: llm_settings)
    monkeypatch.setattr(generate, "ask_json", lambda system, user, settings, max_tokens: ask(system, user))
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 1  # the second call would have been a second 0.60: refused before it was sent
    assert result.number_check["passed"] is False and result.number_check["retried"] is True
    assert result.report["summary"] == "Equity ratio is 83.4 %."  # the first report stays, flagged


def test_a_failing_model_falls_back_to_the_rules_and_the_run_goes_on(tiny_pdf, monkeypatch, llm_settings):
    def broken(system, user):
        raise ConnectionError("the server is down")

    llm_settings.report.language = "en"
    _connect(monkeypatch, llm_settings, broken)
    result = run_pipeline(tiny_pdf)
    status = {s.stage: (s.status, s.note) for s in result.stages}
    assert result.errors == [] and status["report"][0] == "ok" and "the AI report failed" in status["report"][1]
    assert result.report["source"] == "rules" and result.number_check is None
    assert any(w.startswith("report: the AI report failed") and "server is down" in w for w in result.warnings)
    assert result.llm_usage.input_tokens == 0 and result.audit.model is None


class _Sequence(FakeAsk):
    """The answers in turn (the English report, then its translation)."""

    def __init__(self, *answers, **kwargs):
        super().__init__(**kwargs)
        self.answers = iter(answers)

    def __call__(self, system, user):
        self.answer = next(self.answers)
        return super().__call__(system, user)


def test_a_failing_translation_shows_the_paid_english_report_with_a_warning(tiny_pdf, monkeypatch, llm_settings):
    ask = _Sequence(_answer("Short."), {"summary": "only a summary"}, cost=0.01)  # the translation is not a report
    llm_settings.report.language = "cs"
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert result.report["source"] == "llm" and result.report["language"] == "en"  # not thrown away
    assert any(w.startswith("report: the translation into cs failed") for w in result.warnings)
    assert result.llm_usage.cost_usd == pytest.approx(0.02)  # both calls were paid
    assert result.number_check is not None  # the English report is the one that is checked


def test_the_cost_cap_is_the_one_of_the_whole_report_translation_included(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.llm.max_cost_usd = 0.50
    llm_settings.report.language = "cs"
    ask = FakeAsk(_answer("Short."), cost=0.60)  # the English call alone is above the cap: kept, with a warning
    monkeypatch.setattr("src.pipeline.get_settings", lambda: llm_settings)
    # the real cap is checked, then the fake model answers
    monkeypatch.setattr(generate, "ask_json", lambda system, user, settings, max_tokens: ask(system, user))
    result = run_pipeline(tiny_pdf)
    assert len(ask.calls) == 1  # the translation would have been a second 0.60: refused before it was sent
    assert result.report["language"] == "en"
    assert any("translation into cs failed" in w and "nothing was sent" in w for w in result.warnings)
    assert any("the report cost USD 0.60, above llm.max_cost_usd" in w for w in result.warnings)


def test_the_warnings_of_the_english_report_are_kept_with_its_translation(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "cs"
    _connect(monkeypatch, llm_settings, FakeAsk(_answer("Short.")))  # rating "low": the rules give another one
    result = run_pipeline(tiny_pdf)
    assert result.report["language"] == "cs"
    assert any("the model gave rating 'low'" in w for w in result.warnings)


def test_the_audit_names_the_model_that_answered_and_both_prompts(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "cs"
    _connect(monkeypatch, llm_settings, FakeAsk(_answer("Short."), model="answering-model-1"))
    result = run_pipeline(tiny_pdf)
    assert llm_settings.llm.model != "answering-model-1"
    assert result.audit.model == "answering-model-1"
    english, translation = result.audit.prompt_version.split("+")  # the translation prompt is recorded too
    assert english and translation and english != translation


def test_no_model_means_no_call_and_a_rule_based_report(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.offline = True
    ask = FakeAsk()
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert result.report["source"] == "rules" and ask.calls == []
    assert {s.stage: s.note for s in result.stages}["report"] == "offline mode: no LLM call, rule-based assessment"


def test_recompute_after_a_correction_makes_no_model_call(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "en"
    ask = FakeAsk(_answer("Short."))
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert result.report["source"] == "llm" and len(ask.calls) == 1
    recompute(result, llm_settings)
    assert len(ask.calls) == 1  # nobody pays for a new AI report each time a number is corrected
    assert result.report["source"] == "rules"
    assert {s.stage: s.note for s in result.stages}["report"].startswith("numbers changed by a person")


def _ai_result(tiny_pdf, monkeypatch, llm_settings, summary="Short."):
    """A result with an AI report (English, a fake model) and the model that wrote it."""
    llm_settings.report.language = "en"
    ask = FakeAsk(_answer(summary))
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    assert result.report["source"] == "llm" and result.audit.model and result.audit.prompt_version
    return result, ask


def test_after_a_correction_nothing_describes_an_ai_report_that_is_gone(tiny_pdf, monkeypatch, llm_settings):
    result, _ = _ai_result(tiny_pdf, monkeypatch, llm_settings, "Assets are 987.65 billion CZK.")
    assert result.number_check["passed"] is False and any(w.startswith("check_numbers:") for w in result.warnings)
    recompute(result, llm_settings)
    assert result.report["source"] == "rules"
    assert result.number_check is None  # the app would say "every number traced" under the rules' text
    assert result.audit.model is None and result.audit.prompt_version is None
    assert not any(w.startswith("check_numbers:") for w in result.warnings)
    assert {s.stage: s.status for s in result.stages}["check_numbers"] == "skipped"


def test_a_changed_amount_replaces_the_ai_report_with_the_rules_and_clears_its_audit(
    tiny_pdf, monkeypatch, llm_settings
):
    result, ask = _ai_result(tiny_pdf, monkeypatch, llm_settings)
    assets = result.statements.get("total_assets")
    fixed = correct(result, "total_assets", "current", assets + 1000, settings=llm_settings)
    assert fixed.report["source"] == "rules" and fixed.number_check is None and fixed.audit.model is None
    assert len(ask.calls) == 1


def test_confirming_a_value_keeps_the_ai_report_the_person_paid_for(tiny_pdf, monkeypatch, llm_settings):
    result, ask = _ai_result(tiny_pdf, monkeypatch, llm_settings, "Assets are 987.65 billion CZK.")
    calls = len(ask.calls)  # 2: the report with an invented number is written once more (CIPW-17)
    model, prompt, text = result.audit.model, result.audit.prompt_version, result.report["summary"]
    fixed = correct(result, "total_assets", "current", result.statements.get("total_assets"), settings=llm_settings)
    assert fixed.audit.corrections[-1].reason == "confirmed"
    assert fixed.report["source"] == "llm" and fixed.report["summary"] == text  # not thrown away
    assert (fixed.audit.model, fixed.audit.prompt_version) == (model, prompt)
    assert fixed.report["recommendation"]["level"]  # made again from the numbers, by the code
    assert fixed.number_check is not None and "987.65" in fixed.number_check["unverified"]  # checked again
    assert {s.stage: s.note for s in fixed.stages}["report"].endswith("the AI report stays")
    assert len(ask.calls) == calls  # and no new call
    # the flags changed since the model wrote its note: the report says so, once
    assert fixed.report["data_quality_note"].endswith("may be out of date.")
    again = correct(fixed, "equity", "current", fixed.statements.get("equity"), settings=llm_settings)
    assert again.report["data_quality_note"].count("confirmed by a person") == 1


def test_confirming_a_value_keeps_the_record_of_the_retry(tiny_pdf, monkeypatch, llm_settings):
    """CIPW-17: the AI report stays after a confirmation, so does the record that it was written twice (and paid
    twice): `llm_usage` still counts both calls."""
    llm_settings.report.language = "en"
    ask = _Sequence(_answer("Equity ratio is 83.4 %."), _answer("Equity ratio is 84.1 %."), cost=0.01)
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf)
    fields = ("retried", "passed_first_try", "first_unverified", "retry_kept")
    before = {key: result.number_check[key] for key in fields}
    assert before == {"retried": True, "passed_first_try": False, "first_unverified": ["83.4"], "retry_kept": "second"}

    fixed = correct(result, "total_assets", "current", result.statements.get("total_assets"), settings=llm_settings)

    assert fixed.report["source"] == "llm"  # the AI report stays
    assert {key: fixed.number_check[key] for key in fields} == before
    assert any(w.startswith("check_numbers: not in the data (83.4)") and "written again" in w for w in fixed.warnings)
    assert fixed.llm_usage.cost_usd == pytest.approx(0.02) and len(ask.calls) == 2  # two payments, no third


def test_a_report_that_was_written_once_keeps_no_retry_record_after_a_confirmation(
    tiny_pdf, monkeypatch, llm_settings
):
    result, _ = _ai_result(tiny_pdf, monkeypatch, llm_settings)
    fixed = correct(result, "total_assets", "current", result.statements.get("total_assets"), settings=llm_settings)
    check = fixed.number_check
    assert check["retried"] is False and check["passed_first_try"] is True and check["retry_kept"] is None
    assert not any("written again" in w for w in fixed.warnings)


def test_a_kept_czech_report_gets_its_note_in_czech(tiny_pdf, monkeypatch, llm_settings):
    llm_settings.report.language = "cs"
    _connect(monkeypatch, llm_settings, FakeAsk(_answer("Short.")))
    result = run_pipeline(tiny_pdf)
    fixed = correct(result, "total_assets", "current", result.statements.get("total_assets"), settings=llm_settings)
    assert fixed.report["language"] == "cs" and fixed.report["data_quality_note"].endswith("již nemusí platit.")


def test_a_confirmation_that_changes_the_rating_does_not_keep_a_report_that_says_another(
    tiny_pdf, monkeypatch, llm_settings
):
    result, _ = _ai_result(tiny_pdf, monkeypatch, llm_settings)
    real_rate = pipeline.rate
    monkeypatch.setattr(
        pipeline, "rate", lambda *a, **k: real_rate(*a, **k).model_copy(update={"value": "high", "rules": ["R2"]})
    )
    assert result.report["rating"]["value"] != "high"
    fixed = correct(result, "total_assets", "current", result.statements.get("total_assets"), settings=llm_settings)
    assert fixed.report["source"] == "rules" and fixed.number_check is None and fixed.audit.model is None


def test_skip_report_runs_the_deterministic_part_without_any_model_call(tiny_pdf, monkeypatch, llm_settings):
    ask = FakeAsk()
    _connect(monkeypatch, llm_settings, ask)
    result = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True))
    assert ask.calls == [] and result.report is None
    assert {s.stage: s.status for s in result.stages}["report"] == "skipped"


def test_batch_mode_goes_on_after_a_file_that_cannot_be_read(tiny_pdf, tmp_path, capsys):
    folder = tmp_path / "batch"
    folder.mkdir()
    (folder / "12345679_2025_statement.pdf").write_bytes(tiny_pdf.read_bytes())
    (folder / "0000_broken.pdf").write_bytes(b"not a pdf")
    out = tmp_path / "out"
    assert main([str(folder), "--out", str(out), "--skip-report"]) == 1  # one file failed: exit code 1
    assert (out / "12345679_2025_statement.result.json").exists()  # the good file was still done
    captured = capsys.readouterr()
    assert "0000_broken.pdf" in captured.out and "(FAILED)" in captured.out  # which file, and that it failed
    assert "This is not a PDF file" in captured.err  # and why
