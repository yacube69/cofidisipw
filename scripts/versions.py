"""What reads the pages on this machine: the versions that can change a number (CIPW-64).

    python scripts/versions.py            # JSON: OS, Python, Tesseract, the models, the libraries
    python scripts/versions.py --freeze   # name==version of every installed package (requirements.lock)

The Docker image is the reference: its versions are fixed in the Dockerfile and in requirements.lock (docs/ocr.md,
"Versions"). Run it inside the image with `docker compose run --rm fides python scripts/versions.py`. The processor is
listed too: no image can fix it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.settings import get_settings  # noqa: E402
from src.version import tesseract_version  # noqa: E402

# rendering, cleaning and OCR of a page, and the matching of its labels
LIBRARIES = ("pymupdf", "opencv-python-headless", "numpy", "pillow", "pytesseract", "pdfplumber", "rapidfuzz")
DEBIAN = ("tesseract-ocr", "libtesseract5", "libleptonica6")  # the image builds Tesseract itself: only Leptonica
NOT_LOCKED = {"pip", "setuptools", "wheel"}  # the installer itself


def packages() -> dict[str, str]:
    """Normalized name -> version of every installed Python package; of two copies the one that is imported."""
    out: dict[str, str] = {}
    for d in distributions():  # in the order of sys.path, as the import looks for them
        out.setdefault(re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower(), d.version)
    return out


def _debian() -> dict[str, str]:
    if not shutil.which("dpkg-query"):
        return {}
    out = {}
    for name in DEBIAN:
        run = subprocess.run(["dpkg-query", "-W", "-f=${Version}", name], capture_output=True, text=True)
        if run.returncode == 0 and run.stdout:
            out[name] = run.stdout
    return out


def _os() -> str:
    release = Path("/etc/os-release")
    if release.exists():
        match = re.search(r'^PRETTY_NAME="?([^"\n]+)', release.read_text(encoding="utf-8"), re.M)
        if match:
            return match[1]
    return platform.platform()


def _cpu() -> str:
    info = Path("/proc/cpuinfo")
    if info.exists():
        match = re.search(r"^model name\s*:\s*(.+)$", info.read_text(encoding="utf-8", errors="replace"), re.M)
        if match:
            return match[1].strip()
    return platform.processor() or platform.machine()


def versions() -> dict:
    settings = get_settings()
    settings.apply_tesseract()
    installed = packages()
    folder = Path(settings.ocr.tessdata or "")
    folder = folder if folder.is_absolute() else ROOT / folder
    models = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:12] for p in sorted(folder.glob("*.traineddata"))}
    return {
        "os": _os(),
        "cpu": _cpu(),
        "python": platform.python_version(),
        "tesseract": tesseract_version(),
        "models": models,
        "libraries": {name: installed.get(name) for name in LIBRARIES},
        "debian": _debian(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--freeze", action="store_true", help="name==version of every installed package")
    args = parser.parse_args(argv)
    if args.freeze:
        for name, version in sorted(packages().items()):
            if name not in NOT_LOCKED:
                print(f"{name}=={version}")
    else:
        print(json.dumps(versions(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
