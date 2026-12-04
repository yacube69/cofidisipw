"""CIPW-40 / CIPW-24: the pipeline runs end to end and produces a schema-valid Result."""

from pathlib import Path

import pymupdf
import pytest

from src.extraction.types import PageWords, Word
from src.pipeline import REQUIRES, STAGES, Context, _few_values, main, run_pipeline, stage_company, write_result
from src.result import PipelineOptions, Result
from tests.synthetic import make_digital_pdf, make_scanned_pdf

ROOT = Path(__file__).resolve().parents[1]
MICRO = ROOT / "data/raw/25080776_2025_statement.pdf"


@pytest.fixture
def tiny_pdf(tmp_path: Path) -> Path:
    return make_digital_pdf(tmp_path / "12345679_2025_statement.pdf")


def test_missing_statements_are_reported(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Výroční zpráva")
    doc.save(tmp_path / "empty.pdf")
    result = run_pipeline(tmp_path / "empty.pdf", PipelineOptions(skip_report=True))
    assert any("no balance sheet" in e for e in result.errors)
    status = {s.stage: s.status for s in result.stages}
    assert status["locate"] == "error"
    # nothing downstream runs on empty data; report/check_numbers are skipped either way
    assert all(status[name] == "skipped" for name, _ in STAGES[1:])
    assert {s.stage: s.note for s in result.stages}["read"] == "needs locate"


def test_cli_fails_when_a_stage_fails(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Výroční zpráva")
    doc.save(tmp_path / "empty.pdf")
    assert main([str(tmp_path / "empty.pdf"), "--out", str(tmp_path), "--skip-report"]) == 1


def test_real_benchmarks_with_rule_based_report(tiny_pdf):
    result = run_pipeline(tiny_pdf)
    status = {s.stage: (s.status, s.note) for s in result.stages}

    assert result.stubbed_stages == []
    assert status["benchmarks"][0] == "ok"
    assert result.benchmarks["mock"] is False
    assert result.benchmarks["ratios"]["current_ratio"]["light"] is None

    # no API key in the tests: the rule-based assessment (CIPW-55), which needs no number check and calls no model
    assert status["report"] == ("ok", "no AI model connected (no API key): rule-based assessment")
    assert result.report["source"] == "rules" and result.report["mock"] is False and result.report["summary"]
    assert status["check_numbers"][0] == "skipped" and result.number_check is None
    assert result.audit.model is None


def test_benchmark_result_is_a_fresh_copy(tiny_pdf):
    first = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True))
    original = first.benchmarks["ratios"]["current_ratio"]["light"]

    first.benchmarks["ratios"]["current_ratio"]["light"] = "green"

    again = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True))

    assert again.benchmarks["ratios"]["current_ratio"]["light"] == original
    assert again.benchmarks["mock"] is False



def test_requires_names_real_stages():
    names = [name for name, _ in STAGES]
    for stage, deps in REQUIRES.items():
        assert stage in names and all(names.index(d) < names.index(stage) for d in deps), stage


def test_page_override_out_of_range(tiny_pdf):
    result = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True, pages={"balance_sheet": [1, 7]}))
    assert result.stages[0].status == "error"
    assert "pages [7] out of range (the PDF has 2 pages)" in result.errors[0]


def _read(text: str, source: str = "text_layer", conf: float | None = None) -> Result:
    words = [Word(text=t, x0=10 * i, y0=10, x1=10 * i + 8, y1=18, conf=conf) for i, t in enumerate(text.split())]
    pw = PageWords(file="x.pdf", page=4, source=source, width=600, height=800, words=words)  # type: ignore[arg-type]
    return Result(file="x.pdf", pages={"balance_sheet": [4], "income_statement": []}, page_words=[pw])


def test_few_values_are_explained():
    """A near-empty result says why: a format Fides does not read, a scan too poor to read, or other pages."""
    assert "IFRS" in _few_values(_read("Výkaz o finanční pozici Pozemky, budovy a zařízení 1 234"))[0]
    assert "bank statements" in _few_values(_read("Pohledávky za bankami 611 125"))[0]
    assert "mean OCR confidence 41 %" in _few_values(_read("ROZVAHA AKTiVA CELKFM 1 2", "ocr", conf=41))[0]
    assert _few_values(_read("Příloha účetní závěrky")) == [
        "only 0 lines found on pages [4]; if these are not the statements, enter the pages"
    ]


def test_a_statement_read_cleanly_has_no_such_warning(tiny_pdf):
    result = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True))
    assert not [w for w in result.warnings if w.startswith("parse:")], result.warnings
    # the synthetic statement has no income statement: said once, without blaming the file
    assert [w for w in result.warnings if w.startswith("locate:")] == [
        "locate: no income statement found (small companies may publish only the balance sheet); enter its pages "
        "if the PDF has one"
    ]


def _company(ico: str | None, printed_name: str | None = None) -> tuple[Result, Context]:
    result = Result(file="x.pdf")
    result.statements.metadata.ico, result.statements.metadata.company_name = ico, printed_name
    ctx = Context(pdf_path=Path("x.pdf"), options=PipelineOptions(), doc=None)  # type: ignore[arg-type]
    stage_company(result, ctx)
    return result, ctx


def test_the_company_is_looked_up_by_its_ico():
    """CIPW-44: ARES is off in tests (conftest.py), so the dataset snapshot answers."""
    result, ctx = _company("26161516", "MONDI ŠTĚTÍ A.S.")
    assert (result.company.name, result.company.nace_section, result.warnings) == ("Mondi Štětí a.s.", "C", [])
    assert ctx.notes["company"].startswith("ARES lookup disabled: dataset snapshot of")


def test_a_misread_ico_is_reported():
    result, _ = _company("26161516", "Česká pošta, s.p.")  # the statement names another company
    assert result.warnings == [
        "company: the statement names 'Česká pošta, s.p.', ARES 'Mondi Štětí a.s.' for IČO 26161516; check the IČO"
    ]
    result, _ = _company("25556149")
    assert result.company is None and "wrong check digit" in result.warnings[0]
    result, ctx = _company(None)
    assert result.warnings == [] and ctx.notes["company"] == (
        "no IČO on the statement, elsewhere in the PDF or in the file name"
    )


class _Page:
    """A page of a PDF with a text layer, as the company stage reads it."""

    def __init__(self, text: str) -> None:
        self.text = text

    def get_text(self) -> str:
        return self.text


def _elsewhere(monkeypatch, pages: list[str], statement: str, ares: dict[str, str], file: str = "report.pdf"):
    """The company stage on a PDF whose statement pages print no IČO (CIPW-75); `ares` is IČO -> name."""
    from src import pipeline
    from src.integrations.ares import Company

    asked: list[str] = []

    def lookup(ico, settings=None):
        asked.append(ico)
        if ico in ares:
            return Company(ico=ico, name=ares[ico], source="cache"), "ARES, saved answer of 2026-12-04"
        return None, f"IČO {ico} is not in ARES"

    monkeypatch.setattr(pipeline, "lookup", lookup)
    result = Result(file=file)
    words = [Word(text=w, x0=40.0 + 30 * i, y0=40, x1=60.0 + 30 * i, y1=48) for i, w in enumerate(statement.split())]
    result.page_words = [PageWords(file=file, page=9, source="text_layer", width=595, height=842, words=words)]
    doc = [_Page(t) for t in pages]
    ctx = Context(pdf_path=Path(file), options=PipelineOptions(), doc=doc)  # type: ignore[arg-type]
    stage_company(result, ctx)
    return result, ctx, asked


def test_an_ico_printed_elsewhere_counts_when_ares_names_the_company_of_the_statement(monkeypatch):
    pages = ["Auditor: Deloitte Audit s.r.o., IČO: 49620592", "Obchodní firma: Mondi Štětí a.s.\nIČO: 26161516",
             "Mondi Štětí a.s., IČ 261 61 516"]  # fmt: skip
    ares = {"49620592": "Deloitte Audit s.r.o.", "26161516": "Mondi Štětí a.s."}
    result, ctx, _ = _elsewhere(monkeypatch, pages, "Mondi Štětí a.s. ROZVAHA k 31. 12. 2025", ares)
    assert result.statements.metadata.ico == "26161516" and result.company.name == "Mondi Štětí a.s."
    assert ctx.notes["company"] == (
        "IČO from page 2 of the PDF (ARES' name for it is on the statement pages); ARES, saved answer of 2026-12-04"
    )
    assert result.warnings == []


def test_the_parent_of_the_group_is_not_the_company(monkeypatch):
    """"ČEZ" stands inside "ČEZ Distribuce" on the statement pages; the parent's IČO is printed more often."""
    pages = ["ČEZ, a. s., IČO 45274649 " * 4, "", "ČEZ Distribuce, a. s., IČO: 24729035 " * 2]
    ares = {"45274649": "ČEZ, a. s.", "24729035": "ČEZ Distribuce, a. s."}
    result, ctx, _ = _elsewhere(monkeypatch, pages, "ČEZ Distribuce, a. s. Rozvaha v plném rozsahu", ares)
    assert result.statements.metadata.ico == "24729035" and ctx.notes["company"].startswith("IČO from page 3 ")


def test_a_person_an_auditor_or_two_companies_on_the_statement_give_no_ico(monkeypatch):
    pages = ["Sestavila: Irena Tománková, IČ 64464288", "Auditor: Deloitte Audit s.r.o., IČO: 49620592"]
    ares = {"64464288": "Irena Tománková", "49620592": "Deloitte Audit s.r.o."}
    result, ctx, _ = _elsewhere(monkeypatch, pages, "Rozvaha Sestavila: Irena Tománková", ares)
    assert result.statements.metadata.ico is None and result.company is None
    assert ctx.notes["company"] == "no IČO on the statement, elsewhere in the PDF or in the file name"
    # the company and its auditor both on the statement pages: nobody can say which one is meant
    pages.append("Obchodní firma: Mondi Štětí a.s., IČO: 26161516")
    ares["26161516"] = "Mondi Štětí a.s."
    result, _, _ = _elsewhere(monkeypatch, pages, "Mondi Štětí a.s. Rozvaha ověřil Deloitte Audit s.r.o.", ares)
    assert result.statements.metadata.ico is None


def test_the_file_name_comes_last(monkeypatch):
    pages = ["Auditor: Deloitte Audit s.r.o., IČO: 49620592"]
    ares = {"49620592": "Deloitte Audit s.r.o.", "26161516": "Mondi Štětí a.s."}
    result, ctx, asked = _elsewhere(monkeypatch, pages, "Rozvaha", ares, file="26161516_2025_statement.pdf")
    assert result.statements.metadata.ico == "26161516" and result.company.name == "Mondi Štětí a.s."
    assert ctx.notes["company"] == "IČO from the file name; ARES, saved answer of 2026-12-04"
    assert asked == ["49620592", "26161516"]


def test_an_ares_that_does_not_answer_is_asked_once(monkeypatch):
    from src import pipeline

    asked: list[str] = []

    def lookup(ico, settings=None):
        asked.append(ico)
        return None, "ARES not reachable (ConnectTimeout)"

    monkeypatch.setattr(pipeline, "lookup", lookup)
    result = Result(file="report.pdf")
    doc = [_Page("IČO: 26161516, IČO: 49620592, IČO: 45274649")]
    stage_company(result, Context(pdf_path=Path("report.pdf"), options=PipelineOptions(), doc=doc))  # type: ignore[arg-type]
    assert asked == ["26161516"] and result.statements.metadata.ico is None


def test_text_mode_on_scan_fails_read(tiny_pdf, tmp_path):
    scan = make_scanned_pdf(tiny_pdf, tmp_path / "scan.pdf")
    result = run_pipeline(scan, PipelineOptions(skip_report=True, read_mode="text"))
    status = {s.stage: s.status for s in result.stages}
    assert status["read"] == "error" and status["parse"] == "skipped"
    assert any("no text on pages [1, 2]" in e and "--mode auto" in e for e in result.errors)


def test_page_without_text_is_a_warning(tiny_pdf, tmp_path):
    doc = pymupdf.open(tiny_pdf)
    doc.new_page()  # blank page 3
    doc.save(tmp_path / "with_blank.pdf")
    pages = {"balance_sheet": [1, 2, 3], "income_statement": []}
    result = run_pipeline(tmp_path / "with_blank.pdf", PipelineOptions(skip_report=True, read_mode="text", pages=pages))
    assert not result.failed
    assert result.warnings == ["read: no text on pages [3] (read mode 'text' on a scan? use --mode auto or ocr)"]


def test_every_stage_runs_and_is_recorded(tiny_pdf):
    result = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True))
    assert [s.stage for s in result.stages] == [name for name, _ in STAGES]
    assert all(s.status in ("ok", "stub", "skipped") for s in result.stages), result.errors
    assert result.errors == []
    assert {s.stage: s.status for s in result.stages}["report"] == "skipped"


def test_result_roundtrips_through_json(tiny_pdf, tmp_path):
    result = run_pipeline(tiny_pdf)
    path = write_result(result, tmp_path / "out")
    again = Result.model_validate_json(path.read_text(encoding="utf-8"))
    assert again.file == tiny_pdf.name


def test_failing_stage_is_reported_not_raised(tiny_pdf, monkeypatch):
    def boom(result, ctx):
        raise RuntimeError("broken module")

    import src.pipeline as pipeline

    monkeypatch.setattr(pipeline, "STAGES", [("parse", boom)] + pipeline.STAGES[3:])
    result = run_pipeline(tiny_pdf)
    assert result.stages[0].status == "error"
    assert any("broken module" in e for e in result.errors)
    assert len(result.stages) == len(pipeline.STAGES)


def test_cli_writes_result_json(tiny_pdf, tmp_path, capsys):
    assert main([str(tiny_pdf), "--out", str(tmp_path), "--skip-report"]) == 0
    assert (tmp_path / f"{tiny_pdf.stem}.result.json").exists()
    assert tiny_pdf.name in capsys.readouterr().out


@pytest.mark.skipif(not MICRO.exists(), reason="sample statement not available")
def test_real_statement_end_to_end(tmp_path):
    result = run_pipeline(MICRO, PipelineOptions(skip_report=True))
    assert result.errors == []
    assert result.statements.metadata.source_file == MICRO.name
    assert result.statements.get("total_assets") == 10_000_000


def test_group_report_reads_the_individual_statements(tmp_path):
    from tests.synthetic import asset_page_html, liability_page_html
    from tests.test_locate import _pdf

    pdf = _pdf(
        tmp_path / "12345679_2025_report.pdf",
        ["<p>Konsolidovaná účetní závěrka</p>" + asset_page_html(), liability_page_html(),
         "<p>Individuální účetní závěrka</p>" + asset_page_html(), liability_page_html()],
    )  # fmt: skip
    result = run_pipeline(pdf, PipelineOptions(skip_report=True))
    assert result.pages["balance_sheet"] == [3, 4] and result.consolidation == "individual"
    assert "locate: the PDF also has consolidated statements (pages [1, 2]), not read" in result.warnings
    result = run_pipeline(pdf, PipelineOptions(skip_report=True, scope="consolidated"))
    assert result.pages["balance_sheet"] == [1, 2] and result.consolidation == "consolidated"


def test_ratios_are_computed_from_the_statements(tiny_pdf):
    result = run_pipeline(tiny_pdf, PipelineOptions(skip_report=True))
    assert {s.stage: s.status for s in result.stages}["ratios"] == "ok"
    fs = result.statements
    expected = fs.get("current_assets") / fs.get("liabilities_short_term")
    assert result.ratios.get("current_ratio").current.value == pytest.approx(expected, rel=1e-3)
