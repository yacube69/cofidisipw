"""CIPW-64: accuracy figures belong to the versions that read the pages."""

import json
import sys
from pathlib import Path

import pymupdf
import pytest

import src.evaluation as evaluation
from src.extraction.types import PageWords

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import evaluate_extraction  # noqa: E402
import versions  # noqa: E402

DIGITAL = "09840141_2025"  # a three-page statement with a text layer: no OCR, so the test is quick


def _needs_pdf(name: str) -> None:
    gt = json.loads((ROOT / f"data/ground_truth/{name}.json").read_text(encoding="utf-8"))
    if not (ROOT / "data/raw" / gt["file"]).exists():
        pytest.skip("the PDF is not here")


def test_a_page_read_by_another_version_is_read_again(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "CACHE", tmp_path)
    reads = []

    def fake_read(doc, page, mode, config, file):
        reads.append(page)
        return PageWords(file=file, page=page, width=1, height=1, source="text_layer", words=[])

    monkeypatch.setattr(evaluation, "read_page", fake_read)
    doc = pymupdf.open()
    monkeypatch.setattr(evaluation, "reader_versions", lambda: "tesseract 5.4.0")
    evaluation.cached_read(doc, "a.pdf", 1)
    evaluation.cached_read(doc, "a.pdf", 1)
    assert reads == [1]  # from the cache
    monkeypatch.setattr(evaluation, "reader_versions", lambda: "tesseract 5.5.0")
    evaluation.cached_read(doc, "a.pdf", 1)
    assert reads == [1, 1]  # the new version reads the page itself


def test_the_versions_name_what_reads_a_page():
    v = versions.versions()
    assert v["python"] and v["os"] and v["cpu"]
    assert set(v["models"]) >= {"ces.traineddata", "eng.traineddata"}
    assert all(v["libraries"][name] for name in ("pymupdf", "opencv-python-headless", "pytesseract", "rapidfuzz"))
    assert evaluation.reader_versions().startswith("tesseract ")


def test_of_two_copies_the_imported_one_is_named(tmp_path, monkeypatch):
    """A library put before the installed one (PYTHONPATH) is the one that reads the page."""
    folder = tmp_path / "PyMuPDF-99.0.dist-info"
    folder.mkdir()
    (folder / "METADATA").write_text("Metadata-Version: 2.1\nName: PyMuPDF\nVersion: 99.0\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert versions.packages()["pymupdf"] == "99.0"


def test_the_evaluation_writes_its_numbers_and_fails_below_the_threshold(tmp_path, monkeypatch, capsys):
    _needs_pdf(DIGITAL)
    monkeypatch.setattr(evaluation, "CACHE", tmp_path / "cache")
    out = tmp_path / "evaluation.json"
    assert evaluate_extraction.main([DIGITAL, "--json", str(out), "--min-accuracy", "0.5"]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["versions"]["libraries"]["pymupdf"]
    assert report["total"]["fields"] == report["files"][0]["fields"] > 20
    assert "Tesseract" in capsys.readouterr().out.splitlines()[0]

    assert evaluate_extraction.main([DIGITAL, "--min-accuracy", "1.01"]) == 1
    assert "FAILED: accuracy" in capsys.readouterr().out
    assert evaluate_extraction.main([DIGITAL, "--max-silent-errors", "-1"]) == 1
    assert "FAILED: " in capsys.readouterr().out
