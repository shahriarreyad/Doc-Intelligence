"""Excel workbooks (.xlsx via openpyxl, .xls via xlrd).

Formula handling: for .xlsx the workbook is read twice - once for formula
expressions and once for the *cached* values Excel stored on last save. We
report both and never evaluate formulas ourselves. If a formula cell has no
cached value (file produced by a library that did not calculate it) the value
is reported as missing, not computed.
"""
from __future__ import annotations

import io
import logging
from datetime import date, datetime
from typing import Any

from app.processors.base import PageResult, ProcessedDocument, ProcessingError, TableSheet

log = logging.getLogger(__name__)

READ_ONLY_THRESHOLD_BYTES = 15 * 1024 * 1024
MAX_TEXT_ROWS = 3000


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _is_texty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not value.strip().replace(".", "").replace(",", "").isdigit()


def split_sheet(grid: list[list[Any]], name: str, hidden: bool = False) -> TableSheet:
    """Separate a "Label: value" preamble from the main table and detect the header row."""
    rows = [r for r in grid if any(_cell_str(c) for c in r)]
    key_values: dict[str, Any] = {}
    header_idx = None
    for idx, row in enumerate(rows):
        filled = [c for c in row if _cell_str(c)]
        texty = [c for c in filled if _is_texty(c)]
        # a header row has >=3 filled cells that are mostly text labels
        if len(filled) >= 3 and len(texty) >= max(3, int(len(filled) * 0.7)):
            header_idx = idx
            break
        if 1 <= len(filled) <= 3:
            first = _cell_str(filled[0])
            if len(filled) >= 2 and _is_texty(filled[0]):
                key_values[first.rstrip(":").strip()] = filled[1]
            elif ":" in first:
                k, _, v = first.partition(":")
                if v.strip():
                    key_values[k.strip()] = v.strip()
    if header_idx is None:
        # whole sheet is key/value or a headerless table
        if len(key_values) >= max(1, len(rows) // 2):
            return TableSheet(name=name, header=[], rows=[], hidden=hidden, key_values=key_values)
        header_idx = 0
    header = [_cell_str(c) or f"column_{i + 1}" for i, c in enumerate(rows[header_idx])] if rows else []
    body = rows[header_idx + 1:]
    # trailing key/value rows after the table, e.g. "Subtotal | 100.00"
    table_rows: list[list[Any]] = []
    for row in body:
        filled = [c for c in row if _cell_str(c)]
        if len(filled) == 2 and _is_texty(filled[0]) and len(header) > 3:
            key_values[_cell_str(filled[0]).rstrip(":")] = filled[1]
        else:
            table_rows.append(list(row) + [None] * (len(header) - len(row)))
    return TableSheet(name=name, header=header, rows=table_rows, hidden=hidden, key_values=key_values)


def sheet_to_text(sheet: TableSheet) -> str:
    lines = [f"Sheet: {sheet.name}" + (" (hidden)" if sheet.hidden else "")]
    for k, v in sheet.key_values.items():
        lines.append(f"{k}: {_cell_str(v)}")
    if sheet.header:
        lines.append(" | ".join(sheet.header))
    for row in sheet.rows[:MAX_TEXT_ROWS]:
        lines.append(" | ".join(_cell_str(c) for c in row))
    if len(sheet.rows) > MAX_TEXT_ROWS:
        lines.append(f"... {len(sheet.rows) - MAX_TEXT_ROWS} more rows")
    return "\n".join(lines)


def _xlsx_sheets(data: bytes) -> tuple[list[TableSheet], list[str]]:
    import openpyxl

    warnings: list[str] = []
    read_only = len(data) > READ_ONLY_THRESHOLD_BYTES
    try:
        wb_values = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=read_only)
        wb_formulas = None if read_only else openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    except Exception as exc:
        raise ProcessingError(f"Corrupted or unreadable XLSX: {exc}") from exc
    if read_only:
        warnings.append("Large workbook opened in streaming mode: merged cells and formulas are not resolved")

    sheets: list[TableSheet] = []
    for ws in wb_values.worksheets:
        hidden = getattr(ws, "sheet_state", "visible") != "visible"
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
        formulas: dict[str, str] = {}
        if not read_only:
            # fill merged ranges with the top-left value
            for merged in list(ws.merged_cells.ranges):
                top = ws.cell(merged.min_row, merged.min_col).value
                for r in range(merged.min_row, merged.max_row + 1):
                    for c in range(merged.min_col, merged.max_col + 1):
                        if r - 1 < len(grid) and c - 1 < len(grid[r - 1]):
                            grid[r - 1][c - 1] = top
            assert wb_formulas is not None
            wf = wb_formulas[ws.title]
            missing_cache = 0
            for row in wf.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        formulas[cell.coordinate] = cell.value
                        if ws[cell.coordinate].value is None:
                            missing_cache += 1
            if missing_cache:
                warnings.append(
                    f"Sheet '{ws.title}': {missing_cache} formula cell(s) have no cached value; they are treated as missing"
                )
        sheet = split_sheet(grid, ws.title, hidden)
        sheet.formulas = formulas
        sheets.append(sheet)
    wb_values.close()
    return sheets, warnings


def _xls_sheets(data: bytes) -> tuple[list[TableSheet], list[str]]:
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=data, formatting_info=False)
    except Exception as exc:
        raise ProcessingError(f"Corrupted or unreadable XLS: {exc}") from exc
    sheets: list[TableSheet] = []
    for sh in book.sheets():
        grid: list[list[Any]] = []
        for r in range(sh.nrows):
            row: list[Any] = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        row.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
                    except Exception:
                        row.append(cell.value)
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    row.append(None)
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    row.append(None)
                else:
                    row.append(cell.value)
            grid.append(row)
        for (rlo, rhi, clo, chi) in sh.merged_cells:
            top = grid[rlo][clo] if rlo < len(grid) else None
            for r in range(rlo, rhi):
                for c in range(clo, chi):
                    grid[r][c] = top
        sheets.append(split_sheet(grid, sh.name, hidden=bool(sh.visibility)))
    return sheets, ["XLS (BIFF) files expose cached cell values only; formula text is not available"]


def process_excel(data: bytes, file_type: str) -> ProcessedDocument:
    sheets, warnings = _xlsx_sheets(data) if file_type == "xlsx" else _xls_sheets(data)
    if not sheets:
        raise ProcessingError("Workbook contains no sheets")
    pages = [
        PageResult(
            i,
            sheet_to_text(sheet),
            "spreadsheet",
            sheet_name=sheet.name,
            metadata={"rows": len(sheet.rows), "columns": len(sheet.header), "hidden": sheet.hidden,
                      "formula_cells": len(sheet.formulas)},
        )
        for i, sheet in enumerate(sheets, start=1)
    ]
    return ProcessedDocument(
        file_type=file_type,
        page_count=len(sheets),
        pages=pages,
        sheets=sheets,
        warnings=warnings,
        metadata={"sheet_names": [s.name for s in sheets], "hidden_sheets": [s.name for s in sheets if s.hidden]},
    )
