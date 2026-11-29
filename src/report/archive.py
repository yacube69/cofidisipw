from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pymupdf

from src.result import Result


def archive_filename(result: Result) -> str:
    stem = Path(result.file).stem or "analysis"
    return f"{stem}_bundle.zip"


def build_analysis_archive(result: Result, pdf_bytes: bytes | None = None, zoom: float = 2.0) -> bytes:
    """Create a ZIP bundle containing result.json and rendered page images (when PDF is available)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("result.json", result.model_dump_json(indent=2))
        if pdf_bytes:
            with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
                matrix = pymupdf.Matrix(zoom, zoom)
                for idx in range(doc.page_count):
                    jpeg = doc[idx].get_pixmap(matrix=matrix).tobytes("jpeg", jpg_quality=85)
                    zf.writestr(f"pages/page_{idx + 1:03d}.jpg", jpeg)
    return buf.getvalue()


def parse_analysis_archive(archive_bytes: bytes) -> tuple[Result, dict[int, bytes]]:
    """Read result.json and page images from a ZIP bundle."""
    page_images: dict[int, bytes] = {}
    result_raw: str | None = None
    with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
        for name in zf.namelist():
            if name == "result.json":
                result_raw = zf.read(name).decode("utf-8")
            elif name.startswith("pages/") and name.lower().endswith((".jpg", ".jpeg")):
                stem = Path(name).stem  # e.g. page_001
                digits = "".join(ch for ch in stem if ch.isdigit())
                if digits:
                    page_images[int(digits)] = zf.read(name)
    if not result_raw:
        raise ValueError("Archive does not contain result.json")
    return Result.model_validate_json(result_raw), page_images