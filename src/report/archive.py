"""A saved analysis (CIPW-43): one ZIP with the result and its PDF, to open it again in Fides without reading it again.

    result.json     the full `Result`, the words of every page included (corrections need them)
    statement.pdf   the PDF the result was read from, when Fides has it (a sample in the Docker image has none)
    README.txt      what the file is, for a person who opens the ZIP

Opening it stores the result and the PDF like an uploaded file (`POST /api/results/import`): the page images,
corrections and deleting work the same, and OCR and the language model do not run again. Only these names are read,
each up to a limit, so a ZIP that unpacks to far more than its size cannot fill the memory of the server.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from pydantic import ValidationError

from src.result import Result

RESULT = "result.json"
PDF = "statement.pdf"
README = "README.txt"
MAX_RESULT = 64 * 2**20  # a result of a 391-page annual report is a few MB; the page words are only of its statements

_README = """Saved analysis of Fides ({file}).

result.json is the result of the analysis, statement.pdf the PDF it was read from.
Open it in Fides with "Open saved analysis" on the list of statements: nothing is read again.
"""


class ArchiveError(ValueError):
    """The file is not a saved analysis of Fides; `str(exc)` says why, for the person who chose it."""


def _part(raw: str | None, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "", (raw or "").strip())
    return cleaned or fallback


def export_stem(result: Result) -> str:
    """`ICO_year_fides`, the start of the name of every export (task CIPW-43): `26161516_2025_fides`."""
    meta = result.statements.metadata
    ico = _part(meta.ico or (result.company.ico if result.company else None), "unknown")
    if meta.period_end is not None:
        year = str(meta.period_end.year)
    else:
        match = re.search(r"(?:19|20)\d{2}", result.file)
        year = match.group(0) if match else "unknown"
    return f"{ico}_{year}_fides"


def archive_filename(result: Result) -> str:
    return f"{export_stem(result)}.zip"


def build_archive(result: Result, pdf: bytes | None) -> bytes:
    """The ZIP of a saved analysis: the result, and the PDF when there is one."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(RESULT, result.model_dump_json())
        if pdf:
            zf.writestr(PDF, pdf)
        zf.writestr(README, _README.format(file=Path(result.file).name))
    return buf.getvalue()


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """One entry, never more than `limit` bytes, whatever size the ZIP says it has."""
    if info.file_size > limit:
        raise ArchiveError(f"{info.filename} is larger than {limit // 2**20} MB")
    with zf.open(info) as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ArchiveError(f"{info.filename} is larger than {limit // 2**20} MB")
    return data


def read_archive(data: bytes, max_pdf: int) -> tuple[Result, bytes | None]:
    """The result and the PDF of a saved analysis. Raises `ArchiveError` with a message for the person."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ArchiveError("This is not a saved analysis of Fides (not a ZIP file).") from exc
    with zf:
        entries = {info.filename: info for info in zf.infolist()}
        if RESULT not in entries:
            raise ArchiveError(f"This ZIP is not a saved analysis of Fides: it has no {RESULT}.")
        try:
            raw = _read(zf, entries[RESULT], MAX_RESULT)
            pdf = _read(zf, entries[PDF], max_pdf) if PDF in entries else None
        except (zipfile.BadZipFile, EOFError) as exc:  # a damaged entry
            raise ArchiveError(f"The ZIP is damaged ({exc}); save the analysis again.") from exc
    try:
        result = Result.model_validate_json(raw)
    except ValidationError as exc:
        raise ArchiveError(f"{RESULT} is not a result of Fides ({exc.error_count()} errors).") from exc
    if pdf is not None and not pdf.startswith(b"%PDF"):
        raise ArchiveError(f"{PDF} in the ZIP is not a PDF.")
    return result, pdf
