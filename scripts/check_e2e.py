"""End-to-end check of the app in the Docker image (CIPW-18): one analysed statement as the API returned it.

    python scripts/check_e2e.py <view.json> <base_url>

CI uploads a statement to the running container (`POST /api/analyse`) and passes the answer here. The check fails
when a stage failed, nothing was read, the assessment is missing, or the PDF report, the JSON export, the Excel file
or the saved analysis (CIPW-43) cannot be downloaded from the same container. It prints one line per statement for
the log. Standard library only, as it runs on the CI machine outside the image.
"""

from __future__ import annotations

import json
import sys
import urllib.request


def main(argv: list[str]) -> int:
    path, base = argv[0], argv[1].rstrip("/")
    view = json.loads(open(path, encoding="utf-8").read())
    status = {s["stage"]: s["status"] for s in view["stages"]}
    problems = []
    if view.get("errors"):
        problems.append(f"errors: {view['errors'][0].splitlines()[0]}")
    failed = [stage for stage, state in status.items() if state == "error"]
    if failed:
        problems.append(f"failed stages: {failed}")
    total = ((view["statements"]["balance_sheet"].get("total_assets") or {}).get("current") or {}).get("value")
    if total is None:
        problems.append("no total assets read")
    report = view.get("report") or {}
    if not report.get("summary"):
        problems.append("no assessment")
    for url, expected in ((f"{base}/api/results/{view['id']}/report.pdf", b"%PDF"),
                          (f"{base}/api/results/{view['id']}/export", b"{"),
                          (f"{base}/api/results/{view['id']}/export.xlsx", b"PK"),  # CIPW-43
                          (f"{base}/api/results/{view['id']}/export.zip", b"PK")):  # fmt: skip
        with urllib.request.urlopen(url, timeout=60) as response:
            if not response.read(8).startswith(expected):
                problems.append(f"{url} is not what it should be")
    rating = (report.get("rating") or {}).get("value")
    company = view.get("display_name") or "?"
    read = f"total assets {total:,.0f} CZK" if total is not None else "nothing read"
    pages = {k: v for k, v in (view.get("pages") or {}).items() if v}
    scores = ", ".join(f"{m['key']} {m['current']['score']}" for m in (view.get("bankruptcy") or {}).get("models", []))
    print(f"{view['file']}: {company}; {read}; pages {pages}; scores {scores or '-'}; rating {rating}; "
          f"source {report.get('source')}; stages {sorted(set(status.values()))}")  # fmt: skip
    for problem in problems:
        print(f"  PROBLEM: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
