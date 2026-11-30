"""The Excel export of a saved result on the command line (CIPW-43), the same file as *Export Excel* in the app.

    python scripts/export_excel.py outputs/26161516_2025_statement.result.json            # -> outputs/exports/
    python scripts/export_excel.py data/fixtures/result_26161516_2025.json --out .
    docker compose run --rm fides python scripts/export_excel.py outputs/<file>.result.json

The result is the JSON the pipeline writes (`python -m src.pipeline <pdf> --out outputs/`). The file is named
`ICO_year_fides.xlsx`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.report.excel import excel_filename, render_excel  # noqa: E402
from src.result import Result  # noqa: E402
from src.settings import get_settings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("result", type=Path, help="a saved Result JSON (pipeline output or data/fixtures)")
    parser.add_argument("--out", type=Path, help="folder for the file (default: outputs/exports)")
    args = parser.parse_args(argv)
    result = Result.model_validate_json(args.result.read_text(encoding="utf-8"))
    out = args.out or get_settings().paths.outputs / "exports"
    out.mkdir(parents=True, exist_ok=True)
    target = out / excel_filename(result)
    target.write_bytes(render_excel(result))
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
