"""CIPW-43: the Excel export and the saved analysis (export, open again)."""

import io
import zipfile
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from src import api
from src.api import app
from src.report.archive import MAX_RESULT, PDF, RESULT, ArchiveError, build_archive, export_stem, read_archive
from src.report.excel import excel_filename, render_excel
from src.result import Result
from tests.synthetic import make_digital_pdf

client = TestClient(app)
MONDI = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "result_26161516_2025.json"


@pytest.fixture(scope="module")
def mondi() -> Result:
    return Result.model_validate_json(MONDI.read_text(encoding="utf-8"))


def _workbook(data: bytes):
    return openpyxl.load_workbook(io.BytesIO(data))


# ------------------------------------------------------------------------------------------------ Excel


def test_the_excel_file_has_the_data_the_ratios_and_the_checks(mondi):
    wb = _workbook(render_excel(mondi))
    assert wb.sheetnames == ["Data", "Ratios", "Checks"]
    data = wb["Data"]
    headers = [c.value for c in data[1]]
    assert headers[:8] == ["Statement", "Line Key", "Code", "Row", "Label (CZ)", "Label (EN)", "Period", "Value (CZK)"]
    rows = {(r[1], r[6]): r for r in data.iter_rows(min_row=2, values_only=True)}
    assert rows[("total_assets", "current")][7] == mondi.statements.get("total_assets")  # in CZK, not converted
    assert rows[("total_assets", "current")][9] == 20  # the page
    values = sum(1 for st in (mondi.statements.balance_sheet, mondi.statements.income_statement)
                 for item in st.values() for v in item.values() if v is not None)  # fmt: skip
    assert data.max_row - 1 == values
    ratios = wb["Ratios"]
    assert [c.value for c in ratios[1]][-2:] == ["Traffic Light", "Traffic Light (Prior)"]
    assert ratios.max_row - 1 == len(mondi.ratios.ratios)
    assert wb["Checks"].max_row - 1 == len(mondi.validation.checks)


def test_a_correction_by_hand_is_in_the_data_sheet(mondi):
    from src.corrections import correct

    fixed = correct(mondi, "cash", "current", 20_200_000, by="jnovak")
    rows = {(r[1], r[6]): r for r in _workbook(render_excel(fixed))["Data"].iter_rows(min_row=2, values_only=True)}
    cash = rows[("cash", "current")]
    assert cash[7] == 20_200_000 and cash[15] == mondi.statements.get("cash") and cash[16] == 20_200_000
    assert cash[17] == "jnovak"


def test_statements_in_another_currency_name_it_in_the_header(mondi):
    eur = mondi.model_copy(deep=True)
    eur.statements.metadata.currency = "EUR"
    assert [c.value for c in _workbook(render_excel(eur))["Data"][1]][7] == "Value (EUR)"


def test_the_file_names(mondi):
    assert export_stem(mondi) == "26161516_2025_fides"
    assert excel_filename(mondi) == "26161516_2025_fides.xlsx"
    nameless = mondi.model_copy(deep=True)
    nameless.statements.metadata.ico = None
    nameless.company = None
    nameless.statements.metadata.period_end = None
    assert export_stem(nameless) == "unknown_2025_fides"  # the year from the file name


def test_the_excel_export_of_the_app(mondi):
    response = client.get("/api/results/mondi-2025/export.xlsx")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    assert response.headers["content-disposition"] == 'attachment; filename="26161516_2025_fides.xlsx"'
    assert _workbook(response.content).sheetnames == ["Data", "Ratios", "Checks"]


def test_the_command_line(tmp_path):
    from scripts.export_excel import main

    assert main([str(MONDI), "--out", str(tmp_path)]) == 0
    assert _workbook((tmp_path / "26161516_2025_fides.xlsx").read_bytes()).sheetnames == ["Data", "Ratios", "Checks"]


# ------------------------------------------------------------------------------------------------ the ZIP


def test_a_saved_analysis_holds_the_result_and_its_pdf(mondi):
    data = build_archive(mondi, b"%PDF-1.7 the statement")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert sorted(zf.namelist()) == sorted(["README.txt", PDF, RESULT])
    result, pdf = read_archive(data, 2**20)
    assert result == mondi and pdf == b"%PDF-1.7 the statement"
    assert read_archive(build_archive(mondi, None), 2**20)[1] is None  # a sample of the image has no PDF


def _zip(**entries: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name.replace("_", "."), content)
    return buf.getvalue()


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a zip", "not a ZIP file"),
        (_zip(notes_txt=b"hello"), "it has no result.json"),
        (_zip(result_json=b'{"file": 1}'), "is not a result of Fides"),
    ],
)
def test_what_is_not_a_saved_analysis_is_said_so(data, message):
    with pytest.raises(ArchiveError, match=message):
        read_archive(data, 2**20)


def test_a_pdf_in_the_zip_must_be_a_pdf(mondi):
    with pytest.raises(ArchiveError, match="is not a PDF"):
        read_archive(build_archive(mondi, b"MZ an executable"), 2**20)


def test_a_zip_that_unpacks_to_too_much_is_refused(mondi):
    """A small ZIP can unpack to gigabytes: nothing larger than the limit is read."""
    big = _zip(result_json=mondi.model_dump_json().encode(), statement_pdf=b"%PDF" + b"\0" * (3 * 2**20))
    assert len(big) < 2**20  # zeros compress well
    with pytest.raises(ArchiveError, match="larger than 2 MB"):
        read_archive(big, 2 * 2**20)
    assert MAX_RESULT >= 16 * 2**20


# ------------------------------------------------------------------------------------------------ open it again


def test_an_analysed_file_is_saved_and_opened_again_with_its_pdf_and_corrections(tmp_path):
    pdf = make_digital_pdf(tmp_path / "12345679_2025_statement.pdf")
    with pdf.open("rb") as f:
        view = client.post("/api/analyse", files={"file": (pdf.name, f, "application/pdf")}).json()
    fixed = client.post(f"/api/results/{view['id']}/corrections",
                        json={"key": "total_assets", "period": "current", "value": 1_000_000_000}).json()  # fmt: skip
    saved = client.get(f"/api/results/{view['id']}/export.zip")
    assert saved.headers["content-disposition"] == 'attachment; filename="12345679_2025_fides.zip"'

    opened = client.post("/api/results/import", files={"file": ("12345679_2025_fides.zip", saved.content, "x/zip")})
    assert opened.status_code == 200, opened.text
    again = opened.json()
    assert again["id"] != view["id"]
    for key in ("statements", "ratios", "bankruptcy", "report", "validation", "pages"):
        assert again[key] == fixed[key], key
    assert again["audit"]["corrections"] == fixed["audit"]["corrections"]
    assert again["warnings"][:-1] == fixed["warnings"]
    assert again["warnings"][-1].startswith("import: opened again from the saved analysis 12345679_2025_fides.zip")
    # stored like an uploaded file: in the list, with its page images, after a restart too
    assert again["id"] in {r["id"] for r in client.get("/api/results").json()}
    with api._lock:
        api._cache.pop(again["id"])
    assert client.get(f"/api/results/{again['id']}/pages/1").headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/results/{again['id']}").json()["statements"] == fixed["statements"]


def test_a_saved_sample_opens_with_the_page_images_of_the_sample():
    saved = client.get("/api/results/mondi-2025/export.zip").content
    view = client.post("/api/results/import", files={"file": ("mondi.zip", saved, "application/zip")}).json()
    assert client.get(f"/api/results/{view['id']}/pages/20").headers["content-type"] == "image/jpeg"


def test_opening_something_else_is_refused_with_the_reason():
    response = client.post("/api/results/import", files={"file": ("x.zip", b"hello", "application/zip")})
    assert response.status_code == 422 and "not a ZIP file" in response.json()["detail"]


def test_a_pdf_that_does_not_belong_to_the_result_is_refused(mondi, tmp_path):
    other = make_digital_pdf(tmp_path / "other.pdf").read_bytes()  # 2 pages; the result is on pages 20 to 22
    data = build_archive(mondi, other)
    response = client.post("/api/results/import", files={"file": ("x.zip", data, "application/zip")})
    assert response.status_code == 422 and "does not belong" in response.json()["detail"]
