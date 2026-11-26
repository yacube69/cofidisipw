"""Nasty files for the edge-case tests (tests/test_edge_cases.py), made here so no real company data is needed.

`python -m tests.edge_cases` writes them to tests/fixtures/edge_cases/, where they are committed (small files, no
company data), to try by hand with `python -m src.pipeline tests/fixtures/edge_cases --out outputs/edge_check`."""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

from tests.synthetic import _STYLE, asset_page_html, liability_page_html, make_digital_pdf


def _pdf(path: Path, *pages_html: str) -> Path:
    doc = pymupdf.open()
    for html in pages_html:
        page = doc.new_page(width=595, height=842)
        if html:
            page.insert_htmlbox(pymupdf.Rect(40, 40, 555, 800), html)
    doc.save(path)
    return path


def build_all(folder: Path) -> dict[str, Path]:
    """name -> path of every nasty file (the name says what is wrong with it)."""
    folder.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}

    def add(name: str, path: Path) -> None:
        files[name] = path

    p = folder / "not_a_pdf.pdf"
    p.write_text("Dear Sir, this is a letter and not a PDF.", encoding="utf-8")
    add("not_a_pdf", p)
    p = folder / "word_renamed.pdf"
    p.write_bytes(b"PK\x03\x04" + b"\x00" * 60 + b"word/document.xml")
    add("word_renamed", p)
    p = folder / "empty.pdf"
    p.write_bytes(b"")
    add("empty", p)
    good = make_digital_pdf(folder / "balance_sheet_only.pdf")  # a balance sheet and no income statement
    add("balance_sheet_only", good)
    p = folder / "truncated.pdf"
    p.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    add("truncated", p)
    p = folder / "password.pdf"
    pymupdf.open(good).save(p, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    add("password", p)
    add("blank_pages", _pdf(folder / "blank_pages.pdf", "", ""))
    add("letter_no_statements", _pdf(folder / "letter_no_statements.pdf", f"{_STYLE}<p>Dear Sir, thank you for your "
        "order. We confirm delivery on Monday. Best regards.</p>"))  # fmt: skip
    eur = asset_page_html().replace("v celých tisících Kč", "v tis. EUR")
    add("statements_in_eur", _pdf(folder / "statements_in_eur.pdf", eur, liability_page_html()))
    ifrs = asset_page_html("VÝKAZ O FINANČNÍ POZICI").replace("AKTIVA", "AKTIVA IFRS")
    add("ifrs_like", _pdf(folder / "ifrs_like.pdf", ifrs, liability_page_html()))
    return files


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/edge_cases")
    for name, path in build_all(target).items():
        print(f"{name}: {path}")
