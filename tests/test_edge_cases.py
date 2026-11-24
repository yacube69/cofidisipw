"""Files Fides has never seen: every case ends in a clear message (what happened, what to do), never in a crash and
never in a wrong result shown as right. The files are built by tests/edge_cases.py."""

import json
from pathlib import Path

import pytesseract
import pytest
from fastapi.testclient import TestClient

from src import pipeline
from src.api import app
from src.extraction.numbers import detect_currency
from src.inputcheck import InputRejected, NotAPdf, open_pdf
from src.pipeline import NO_CZECH, NO_TESSERACT, main, run_pipeline
from src.result import PipelineOptions
from src.settings import get_settings
from tests.edge_cases import build_all

FOLDER = Path(__file__).parent / "fixtures" / "edge_cases"


@pytest.fixture(scope="module")
def nasty():
    """The committed files, by name (tests/fixtures/edge_cases/*.pdf)."""
    return {path.stem: path for path in sorted(FOLDER.glob("*.pdf"))}


def test_the_committed_files_are_the_ones_the_builder_makes(tmp_path):
    """tests/edge_cases.py is how the files are made again: same names, and the text ones are the same text."""
    built = build_all(tmp_path)
    assert sorted(p.stem for p in FOLDER.glob("*.pdf")) == sorted(built)
    for name in ("not_a_pdf", "word_renamed", "empty"):
        assert (FOLDER / f"{name}.pdf").read_bytes() == built[name].read_bytes()


def _stage(result, name):
    return next(s for s in result.stages if s.stage == name)


# ------------------------------------------------------------------------------------ the file itself (step 1)


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("not_a_pdf", "This is not a PDF file, it looks like a text file"),
        ("word_renamed", "it looks like a Word, Excel or other Office file"),
        ("empty", "The file is empty"),
        ("truncated", "The PDF is damaged and cannot be opened"),
        ("password", "The PDF is protected by a password. Remove the password"),
    ],
)
def test_a_file_that_cannot_be_opened_is_a_failed_result_with_the_reason(nasty, name, message):
    result = run_pipeline(nasty[name])
    assert result.failed and not result.page_words
    locate = _stage(result, "locate")
    assert locate.status == "error" and message in locate.note
    assert result.errors == [f"locate: {locate.note}"]  # no traceback in the errors
    assert all(s.status == "skipped" for s in result.stages if s.stage != "locate")
    assert result.audit.finished_at is not None
    json.loads(result.model_dump_json())  # it can be saved and shown like any result


def test_every_message_says_what_to_do(nasty):
    for name in ("not_a_pdf", "word_renamed", "empty", "truncated", "password"):
        with pytest.raises(InputRejected) as error:
            open_pdf(nasty[name])
        assert any(w in str(error.value) for w in ("try again", "Try again")), name
    with pytest.raises(NotAPdf):
        open_pdf(nasty["not_a_pdf"])


def test_a_file_that_is_not_there_is_said_so(tmp_path):
    with pytest.raises(InputRejected, match="was not found"):
        open_pdf(tmp_path / "nothing.pdf")


def test_a_very_long_pdf_is_refused_unless_the_pages_are_entered(nasty, monkeypatch):
    settings = get_settings().model_copy(deep=True)
    settings.input.max_pages = 1
    monkeypatch.setattr(pipeline, "get_settings", lambda: settings)
    result = run_pipeline(nasty["balance_sheet_only"])  # 2 pages
    assert result.failed and "has 2 pages, above the limit of 1" in _stage(result, "locate").note
    assert "Enter the page numbers" in _stage(result, "locate").note
    result = run_pipeline(nasty["balance_sheet_only"], PipelineOptions(pages={"balance_sheet": [1, 2]}))
    assert not result.failed  # the locator is not searching, so the limit does not protect anything


def test_a_file_above_the_size_limit_is_refused(nasty, tmp_path):
    settings = get_settings().model_copy(deep=True)
    settings.input.max_mb = 1
    big = tmp_path / "big.pdf"
    big.write_bytes(nasty["balance_sheet_only"].read_bytes() + b"\0" * 2**20)
    with pytest.raises(InputRejected, match="above the limit of 1 MB"):
        open_pdf(big, settings)


# ------------------------------------------------------------------------------ what the stages find (steps 2-4)


@pytest.mark.parametrize("name", ["blank_pages", "letter_no_statements"])
def test_no_statements_found_says_to_enter_the_pages(nasty, name):
    result = run_pipeline(nasty[name])
    locate = _stage(result, "locate")
    assert result.failed and locate.status == "error"
    assert locate.note.startswith("no balance sheet or income statement found")
    assert "enter the page numbers of the statements by hand" in locate.note
    assert all(s.status == "skipped" for s in result.stages if s.stage != "locate")


def test_a_balance_sheet_without_income_statement_continues_and_marks_the_missing_ratios(nasty):
    result = run_pipeline(nasty["balance_sheet_only"], PipelineOptions(skip_report=True))
    assert not result.failed
    assert any(w.startswith("locate: no income statement found") for w in result.warnings)
    ratios = {r.key: r for r in result.ratios.ratios}
    assert ratios["debt_ratio"].current.value is not None  # what the balance sheet gives
    for key in ("roa", "ros", "ebitda_margin", "interest_coverage"):  # what needs the income statement
        assert ratios[key].current.value is None and ratios[key].current.flag == "missing"
        assert "not found" in ratios[key].current.reason


def test_statements_in_a_foreign_currency_are_flagged(nasty):
    result = run_pipeline(nasty["statements_in_eur"], PipelineOptions(skip_report=True))
    warning = next(w for w in result.warnings if "not Czech crowns" in w)
    assert "seem to be in EUR" in warning and "shown as CZK but are in EUR" in warning


def test_a_czech_file_has_no_currency_warning(nasty):
    result = run_pipeline(nasty["balance_sheet_only"], PipelineOptions(skip_report=True))
    assert not any("not Czech crowns" in w for w in result.warnings)


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("(v tis. EUR)", "EUR"),
        ("Amounts in USD thousand", "USD"),
        ("v celých EUR", "EUR"),
        ("Částky v mil. PLN", "PLN"),
        ("Aktiva celkem (EUR)", "EUR"),
        ("Total 1 250 €", "EUR"),
        ("v celých tisících Kč", None),
        ("v tis. Kč, in CZK", None),
        ("Eurotunnel s.r.o. rozvaha", None),
        ("", None),
    ],
)
def test_detect_currency(text, currency):
    assert detect_currency(text) == currency


def test_an_ifrs_like_statement_is_flagged(nasty):
    result = run_pipeline(nasty["ifrs_like"], PipelineOptions(skip_report=True))
    assert any("look like IFRS" in w for w in result.warnings)


# ------------------------------------------------------------------------------------- Tesseract and the model (5)


def _raising(exc):
    def read_page(*args, **kwargs):
        raise exc

    return read_page


def test_a_missing_tesseract_is_said_as_it_is(nasty, monkeypatch):
    monkeypatch.setattr(pipeline, "read_page", _raising(pytesseract.TesseractNotFoundError()))
    result = run_pipeline(nasty["balance_sheet_only"], PipelineOptions(skip_report=True))
    read = _stage(result, "read")
    assert result.failed and read.status == "error" and read.note == NO_TESSERACT
    assert "Install Tesseract" in read.note and "Traceback" not in "\n".join(result.errors[:1])


def test_missing_czech_data_is_said_as_it_is(nasty, monkeypatch):
    error = pytesseract.TesseractError(1, "Failed loading language 'ces'. Error opening data file ces.traineddata")
    monkeypatch.setattr(pipeline, "read_page", _raising(error))
    result = run_pipeline(nasty["balance_sheet_only"], PipelineOptions(skip_report=True))
    assert _stage(result, "read").note == NO_CZECH.format(lang="ces")
    assert "tessdata_prefix" in NO_CZECH


def test_another_tesseract_error_is_not_hidden_as_a_missing_language(nasty, monkeypatch):
    monkeypatch.setattr(pipeline, "read_page", _raising(pytesseract.TesseractError(1, "out of memory")))
    result = run_pipeline(nasty["balance_sheet_only"], PipelineOptions(skip_report=True))
    assert "TesseractError" in _stage(result, "read").note and "traineddata" not in _stage(result, "read").note


# ------------------------------------------------------------------------------------ command line and web app


def test_the_command_line_goes_on_after_a_bad_file_and_says_why(nasty, tmp_path, capsys):
    folder = tmp_path / "in"
    folder.mkdir()
    for name in ("empty", "password", "balance_sheet_only"):
        (folder / f"{name}.pdf").write_bytes(nasty[name].read_bytes())
    out = tmp_path / "out"
    code = main([str(folder), "--out", str(out), "--skip-report"])
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert code == 1  # one of them is not a good result, the others are still there
    assert sorted(p.name for p in out.glob("*.result.json")) == [
        "balance_sheet_only.result.json", "empty.result.json", "password.result.json"  # fmt: skip
    ]
    assert "The file is empty" in text and "protected by a password" in text


client = TestClient(app)


def _post(path, name="statement.pdf", **data):
    with path.open("rb") as f:
        return client.post("/api/analyse", files={"file": (name, f, "application/pdf")}, data=data)


@pytest.mark.parametrize(
    ("name", "status", "message"),
    [
        ("not_a_pdf", 415, "This is not a PDF file"),
        ("word_renamed", 415, "Office file"),
        ("empty", 422, "The file is empty"),
        ("truncated", 422, "damaged"),
        ("password", 422, "protected by a password"),
    ],
)
def test_the_web_app_answers_with_the_message(nasty, name, status, message):
    response = _post(nasty[name])
    assert response.status_code == status and message in response.json()["detail"]
