"""The Excel export of a result (CIPW-43): what Fides read, the ratios and the checks, as three sheets.

    Data     every value of both statements and all periods: line, code, labels, amount, printed text, page, source,
             OCR confidence, line match, review flag and the correction by hand
    Ratios   value, formula, flag and traffic light of both years and the change
    Checks   every accounting check with what it expected and what was read

The file is `ICO_year_fides.xlsx` (`src/report/archive.export_stem`). Amounts are in the currency of the statements
(`statements.metadata.currency`, CZK unless they are printed in another one) and never converted.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.line_items import load_dictionary
from src.report.archive import export_stem
from src.result import Result
from src.schema import LineItem, Period, Value

HEADER_FILL = PatternFill(start_color="1F3A5F", end_color="1F3A5F", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
BOLD_FONT = Font(bold=True, size=10)
NORMAL_FONT = Font(size=10)
MUTED_FONT = Font(color="666666", size=10)

FLAG_FILLS: dict[str, PatternFill] = {
    "ok": PatternFill(start_color="E6F4EA", end_color="E6F4EA", fill_type="solid"),
    "unreliable": PatternFill(start_color="FEF7E0", end_color="FEF7E0", fill_type="solid"),
    "not_meaningful": PatternFill(start_color="F1F3F4", end_color="F1F3F4", fill_type="solid"),
    "missing": PatternFill(start_color="FCE8E6", end_color="FCE8E6", fill_type="solid"),
}

PASS_FILL = PatternFill(start_color="E6F4EA", end_color="E6F4EA", fill_type="solid")
FAIL_FILL = PatternFill(start_color="FCE8E6", end_color="FCE8E6", fill_type="solid")
WARN_FILL = PatternFill(start_color="FEF7E0", end_color="FEF7E0", fill_type="solid")


def excel_filename(result: Result) -> str:
    """`ICO_year_fides.xlsx`."""
    return f"{export_stem(result)}.xlsx"


def _style_header(ws, headers: list[str]) -> None:
    ws.append(headers)
    ws.freeze_panes = "A2"
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center" if col_idx > 2 else "left", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24


def _autofit_columns(ws, min_width: int = 10, max_width: int = 44) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        longest = 0
        for cell in col:
            val = "" if cell.value is None else str(cell.value)
            longest = max(longest, max((len(line) for line in val.splitlines()), default=0))
        ws.column_dimensions[col_letter].width = max(min_width, min(max_width, longest + 3))


def _latest_corrections(result: Result) -> dict[tuple[str, str], dict[str, Any]]:
    mapping: dict[tuple[str, str], dict[str, Any]] = {}
    if not result.audit or not result.audit.corrections:
        return mapping
    for corr in result.audit.corrections:
        mapping[(corr.key, corr.period)] = {
            "old": corr.old,
            "new": corr.new,
            "by": corr.by,
            "at": corr.at.isoformat(timespec="seconds") if corr.at else None,
            "reason": corr.reason,
        }
    return mapping


def _populate_data_sheet(ws, result: Result) -> None:
    headers = [
        "Statement",
        "Line Key",
        "Code",
        "Row",
        "Label (CZ)",
        "Label (EN)",
        "Period",
        f"Value ({result.statements.metadata.currency or 'CZK'})",
        "Raw Text",
        "Page",
        "Source",
        "OCR Conf",
        "Match Score",
        "Needs Review",
        "Confirmed By",
        "Corrected From",
        "Corrected To",
        "Corrected By",
        "Correction Note",
    ]
    _style_header(ws, headers)

    dictionary = load_dictionary()
    en_names = {d.key: d.en for d in dictionary.lines}
    cz_names = {d.key: d.label for d in dictionary.lines}
    corrections = _latest_corrections(result)

    periods: tuple[Period, ...] = ("gross", "adjustment", "current", "prior")
    statements_spec: tuple[tuple[str, dict[str, LineItem]], ...] = (
        ("balance_sheet", result.statements.balance_sheet),
        ("income_statement", result.statements.income_statement),
    )

    for stmt_name, items in statements_spec:
        for key, item in items.items():
            for period in periods:
                val: Value | None = getattr(item, period)
                if val is None:
                    continue
                corr = corrections.get((key, period))
                row_values: list[Any] = [
                    stmt_name,
                    key,
                    item.code,
                    item.row,
                    item.label or cz_names.get(key),
                    en_names.get(key),
                    period,
                    val.value,
                    val.raw,
                    val.page,
                    val.source,
                    val.ocr_conf,
                    val.match_score,
                    "yes" if val.needs_review else "no",
                    val.confirmed_by,
                    corr["old"] if corr else None,
                    corr["new"] if corr else None,
                    corr["by"] if corr else None,
                    corr["reason"] if corr else None,
                ]
                ws.append(row_values)
                current_row = ws.max_row
                ws.cell(row=current_row, column=1).font = NORMAL_FONT
                ws.cell(row=current_row, column=2).font = BOLD_FONT
                if val.value is not None:
                    ws.cell(row=current_row, column=8).number_format = "#,##0.00"
                if corr and corr["old"] is not None:
                    ws.cell(row=current_row, column=16).number_format = "#,##0.00"
                if corr and corr["new"] is not None:
                    ws.cell(row=current_row, column=17).number_format = "#,##0.00"
                if val.needs_review:
                    ws.cell(row=current_row, column=14).fill = WARN_FILL

    _autofit_columns(ws)


def _format_ratio_num(cell, value: float | None, unit: str) -> None:
    if value is None:
        return
    if unit == "%":
        cell.number_format = "0.00"
    elif unit == "days":
        cell.number_format = "0.0"
    else:
        cell.number_format = "0.00"


def _populate_ratios_sheet(ws, result: Result) -> None:
    headers = [
        "Group",
        "Key",
        "Name",
        "Formula",
        "Unit",
        "Current Value",
        "Current Flag",
        "Current Reason",
        "Prior Value",
        "Prior Flag",
        "Prior Reason",
        "YoY Change",
        "Traffic Light",
        "Traffic Light (Prior)",
    ]
    _style_header(ws, headers)
    lights = (result.benchmarks or {}).get("ratios") or {}

    if result.ratios is None:
        _autofit_columns(ws)
        return

    for ratio in result.ratios.ratios:
        ws.append(
            [
                ratio.group,
                ratio.key,
                ratio.name,
                ratio.formula,
                ratio.unit,
                ratio.current.value,
                ratio.current.flag,
                ratio.current.reason,
                ratio.prior.value,
                ratio.prior.flag,
                ratio.prior.reason,
                ratio.change,
                (lights.get(ratio.key) or {}).get("light"),
                (lights.get(ratio.key) or {}).get("prior_light"),
            ]
        )
        r_idx = ws.max_row
        ws.cell(row=r_idx, column=1).font = MUTED_FONT
        ws.cell(row=r_idx, column=3).font = BOLD_FONT

        _format_ratio_num(ws.cell(row=r_idx, column=6), ratio.current.value, ratio.unit)
        _format_ratio_num(ws.cell(row=r_idx, column=9), ratio.prior.value, ratio.unit)
        _format_ratio_num(ws.cell(row=r_idx, column=12), ratio.change, ratio.unit)

        cur_fill = FLAG_FILLS.get(ratio.current.flag)
        if cur_fill:
            ws.cell(row=r_idx, column=7).fill = cur_fill
        prior_fill = FLAG_FILLS.get(ratio.prior.flag)
        if prior_fill:
            ws.cell(row=r_idx, column=10).fill = prior_fill

    _autofit_columns(ws)


def _populate_checks_sheet(ws, result: Result) -> None:
    headers = [
        "Check Name",
        "Period",
        "Passed",
        "Severity",
        "Relation",
        "Expected",
        "Actual",
        "Difference",
        "Fields",
        "Message",
    ]
    _style_header(ws, headers)

    if result.validation is None:
        _autofit_columns(ws)
        return

    for chk in result.validation.checks:
        ws.append(
            [
                chk.name,
                chk.period,
                "PASS" if chk.passed else "FAIL",
                chk.severity,
                chk.relation,
                chk.expected,
                chk.actual,
                chk.difference,
                ", ".join(chk.fields),
                chk.message,
            ]
        )
        r_idx = ws.max_row
        ws.cell(row=r_idx, column=1).font = BOLD_FONT

        status_cell = ws.cell(row=r_idx, column=3)
        if chk.passed:
            status_cell.fill = PASS_FILL
        elif chk.severity == "warning":
            status_cell.fill = WARN_FILL
        else:
            status_cell.fill = FAIL_FILL

        for col_idx in (6, 7, 8):
            c = ws.cell(row=r_idx, column=col_idx)
            if c.value is not None:
                c.number_format = "#,##0.00"

    _autofit_columns(ws)


def render_excel(result: Result) -> bytes:
    """Render a Result into an .xlsx workbook bytes payload with Data, Ratios, and Checks sheets."""
    wb = Workbook()
    ws_data = wb.active
    ws_data.title = "Data"
    ws_ratios = wb.create_sheet(title="Ratios")
    ws_checks = wb.create_sheet(title="Checks")

    _populate_data_sheet(ws_data, result)
    _populate_ratios_sheet(ws_ratios, result)
    _populate_checks_sheet(ws_checks, result)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
