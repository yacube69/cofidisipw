"""CIPW-71: docs/licenses.md names every package the image and the web app ship, at the version they ship."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LICENSES = (ROOT / "docs" / "licenses.md").read_text(encoding="utf-8")


def _rows(section: str) -> dict[str, str]:
    """The rows `| `name` | version | license | note |` of one section of the page."""
    part = LICENSES.split(f"\n## {section}\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+?) \| ([^|]+?) \|", part, re.M)
    assert all(license.strip() for _, _, license in rows)
    return {name: version for name, version, _ in rows}


def _locked() -> dict[str, str]:
    lines = (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines()
    lines = [line.split("#")[0].strip() for line in lines]
    return dict(line.split("==") for line in lines if line)


def _shipped_web_packages() -> dict[str, str]:
    """The dependencies of web/package.json and what they need, with the versions of the lock."""
    dependencies = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["dependencies"]
    packages = json.loads((ROOT / "web" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    shipped: dict[str, str] = {}
    todo = list(dependencies)
    while todo:
        name = todo.pop()
        if name in shipped:
            continue
        entry = packages[f"node_modules/{name}"]
        shipped[name] = entry["version"]
        todo.extend(entry.get("dependencies", {}))
    return shipped


def test_every_python_package_of_the_image_is_listed_at_its_version():
    assert _rows("Python packages") == _locked()


def test_every_web_package_of_the_app_is_listed_at_its_version():
    assert _rows("Web app") == _shipped_web_packages()
