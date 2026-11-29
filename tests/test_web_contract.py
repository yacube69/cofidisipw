"""What the web app and Python have to agree on and no type can check: texts the app recognises."""

import re
from pathlib import Path

import pymupdf

from src.pipeline import run_pipeline

WEB = Path(__file__).resolve().parents[1] / "web" / "src"


def test_the_app_recognises_the_error_of_a_file_without_statements(tmp_path):
    """The app offers to enter the pages by hand for this error only (CIPW-46, web/src/lib/errors.ts)."""
    known = re.search(r'NO_STATEMENTS = "([^"]+)"', (WEB / "lib" / "errors.ts").read_text(encoding="utf-8"))
    assert known
    pdf = tmp_path / "letter.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Dear Sir, thank you for your order. Best regards.")
        doc.save(pdf)
    assert run_pipeline(pdf).errors[0].startswith(known.group(1))
