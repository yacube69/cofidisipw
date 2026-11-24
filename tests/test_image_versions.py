"""CIPW-64: the Docker image changes only when a version is changed on purpose."""

import re
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")


def _lines(name: str) -> list[str]:
    lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
    return [line.split("  #")[0].strip() for line in lines if line.strip() and not line.startswith("#")]


def _locked() -> dict[str, str]:
    return dict(line.split("==") for line in _lines("requirements.lock"))


def test_every_package_of_the_lock_has_one_exact_version():
    lines = _lines("requirements.lock")
    assert all(re.fullmatch(r"[a-z0-9-]+==[0-9][0-9a-z.+!]*", line) for line in lines), lines
    names = [line.split("==")[0] for line in lines]
    assert names == sorted(set(names))


def test_the_lock_has_everything_requirements_txt_asks_for():
    """A package added to requirements.txt (or a raised minimum) must reach the lock, or the image would lack it."""
    locked = _locked()
    for line in _lines("requirements.txt"):
        wanted = Requirement(line)
        name = re.sub(r"[-_.]+", "-", wanted.name).lower()
        assert name in locked, f"{name} is missing in requirements.lock (docs/ocr.md, Versions)"
        assert wanted.specifier.contains(locked[name]), f"requirements.lock has {name} {locked[name]}, wanted {line}"


def test_the_base_images_are_fixed_by_digest():
    images = re.findall(r"^FROM (\S+)", DOCKERFILE, re.M)
    assert len(images) == 2
    assert all(re.fullmatch(r"[a-z]+:\d+\.\d+\.\d+-[a-z-]+@sha256:[0-9a-f]{64}", image) for image in images), images


def test_tesseract_and_the_python_packages_are_fixed():
    for package in ("tesseract-ocr", "libtesseract5", "libleptonica6", "tesseract-ocr-ces", "tesseract-ocr-eng"):
        assert re.search(rf"^\s+{package}=\S+ \\$", DOCKERFILE, re.M), package
    assert "--no-deps -r requirements.lock" in DOCKERFILE and "-r requirements.txt" not in DOCKERFILE
