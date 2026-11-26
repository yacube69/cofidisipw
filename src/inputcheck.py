"""The file Fides is given: is it a PDF it can read? Every answer says what happened and what to do.

A standalone tool meets files nobody has seen: a Word file renamed to .pdf, an empty upload, a download that stopped
half way, a PDF with a password, a 900-page group report. None of these may end in a traceback or in a result that
looks right. `open_pdf` opens the file or raises `InputRejected` with a message for the person who uploaded it; the
pipeline turns that into a failed result (`run_pipeline`) and the API into HTTP 422.

What happens later in the pipeline (no statements found, IFRS, a balance sheet without income statement, a missing
Tesseract) is handled by the stages themselves; see docs/pipeline.md, "Files that cannot be read".
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

from src.settings import Settings, get_settings

HEAD = 1024  # a PDF starts with "%PDF" within its first kilobyte (the standard allows some bytes before it)

# what a file is, by its first bytes, for the message "this is a ... not a PDF"
_SIGNATURES: list[tuple[bytes, str]] = [
    (b"PK\x03\x04", "a Word, Excel or other Office file (or a ZIP archive)"),
    (b"\xd0\xcf\x11\xe0", "an old Word or Excel file"),
    (b"\x89PNG", "an image"),
    (b"\xff\xd8\xff", "an image"),
    (b"II*\x00", "an image"),
    (b"MM\x00*", "an image"),
    (b"GIF8", "an image"),
    (b"{\\rtf", "a Word (RTF) file"),
    (b"<?xml", "an XML file"),
    (b"<html", "a web page"),
    (b"<!DOC", "a web page"),
]


class InputRejected(Exception):
    """The file cannot be read at all. `str(exc)` is the message for the user: what happened and what to do."""


class NotAPdf(InputRejected):
    """The file is not a PDF (the API answers 415 for it)."""


def _kind(head: bytes) -> str:
    start = head.lstrip()[:16]
    for signature, kind in _SIGNATURES:
        if start.lower().startswith(signature.lower()):
            return kind
    printable = head and all(b >= 9 and (b < 127 or b > 159) for b in head[:200])
    return "a text file" if printable else "a file of another kind"


def open_pdf(
    path: str | Path, settings: Settings | None = None, pages_given: bool = False, max_mb: float | None = None
) -> pymupdf.Document:
    """The open PDF; the caller closes it. Raises `InputRejected` for a missing, empty, non-PDF, damaged,
    password-protected, page-less or too long file. `pages_given`: the person entered the statement pages, so the
    page limit (which protects the page locator) does not apply. `max_mb`: the size limit of the caller, the app's
    own (`api.max_upload_mb`); without it the limit of the command line (`input.max_mb`) applies."""
    settings = settings or get_settings()
    limit_mb = max_mb if max_mb is not None else settings.input.max_mb
    path = Path(path)
    if not path.is_file():
        raise InputRejected(f"The file '{path.name}' was not found. Check the name and the folder and try again.")
    size = path.stat().st_size
    if size == 0:
        raise InputRejected("The file is empty (0 bytes). The upload or the download probably failed: get the file "
                            "again and try again.")  # fmt: skip
    if size > limit_mb * 2**20:
        raise InputRejected(f"The file is {size / 2**20:.0f} MB, above the limit of {limit_mb:g} MB. Send "
                            "only the pages with the balance sheet and the income statement.")  # fmt: skip
    with path.open("rb") as f:
        head = f.read(HEAD)
    if b"%PDF" not in head:
        raise NotAPdf(
            f"This is not a PDF file, it looks like {_kind(head)}. Fides reads PDF files of annual reports and "
            "financial statements: export or save the document as PDF and try again."
        )
    try:
        # from the bytes, not the path: a file that stays open cannot be deleted on Windows (the app's temporary
        # folder), and a damaged PDF would end as a server error there
        doc = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
    except Exception as exc:  # a PDF that stops before its end, a broken structure
        raise InputRejected("The PDF is damaged and cannot be opened (the download may have stopped half way). "
                            "Download or export it again and try again.") from exc  # fmt: skip
    try:
        if doc.needs_pass:
            raise InputRejected("The PDF is protected by a password. Remove the password (open it, then print or "
                                "save it as a new PDF) and try again.")  # fmt: skip
        if doc.page_count == 0:
            raise InputRejected("The PDF has no pages. Check that it is the right file and try again.")
        if doc.page_count > settings.input.max_pages and not pages_given:
            raise InputRejected(f"The PDF has {doc.page_count} pages, above the limit of {settings.input.max_pages}. "
                                "Enter the page numbers of the balance sheet and the income statement (then the "
                                "limit does not apply) or send only those pages.")  # fmt: skip
    except InputRejected:
        doc.close()
        raise
    return doc
