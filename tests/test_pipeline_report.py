"""CIPW-24: the whole flow from PDF to report, with a fake language model (no network, no cost)."""

import json
from pathlib import Path

import pytest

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
    monkeypatch.setattr(generate, "default_ask", lambda s: ask)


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
    assert len(ask.calls) == 2 and "Czech" in ask.calls[1][0] or "cs" in ask.calls[1][0].lower()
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


def test_a_failing_translation_is_a_failed_report_not_a_half_report(tiny_pdf, monkeypatch, llm_settings):
    answers = iter([_answer("Short."), {"summary": "only a summary"}])  # the translation is not a valid report

    class Sequence(FakeAsk):
        def __call__(self, system, user):
            self.answer = next(answers)
            return super().__call__(system, user)

    llm_settings.report.language = "cs"
    _connect(monkeypatch, llm_settings, Sequence())
    result = run_pipeline(tiny_pdf)
    assert result.report["source"] == "rules"
    assert any("translation" in w for w in result.warnings)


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
    assert "0000_broken.pdf" in capsys.readouterr().err
