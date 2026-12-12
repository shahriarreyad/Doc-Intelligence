"""Deterministic extraction from spreadsheet structure (XLSX/XLS/CSV).

Spreadsheets already carry structure, so header/label mapping is more reliable
than sending cells to an LLM. Two layouts are recognised:

* **Invoice form**: ``Label | value`` pairs (Invoice Number, Date, Total...) plus
  an optional line-item table, possibly on separate sheets.
* **Ledger**: a table with one invoice per row (an ``invoice number`` column).
"""
from __future__ import annotations

import re
from typing import Any

from app.extraction.schemas import RawExtraction, RawField, RawLineItem
from app.processors.base import TableSheet
from app.processors.excel_processor import _cell_str

SPREADSHEET_VERSION = "spreadsheet-rules-v1.1"

SYNONYMS: dict[str, list[str]] = {
    "invoice_number": ["invoice number", "invoice no", "invoice #", "invoice id", "inv no", "inv #", "invoice", "document number", "bill number", "receipt number", "reference"],
    "invoice_date": ["invoice date", "date", "issue date", "bill date", "document date", "transaction date"],
    "supplier_name": ["supplier", "supplier name", "vendor", "vendor name", "seller", "from", "issuer", "company"],
    "customer_name": ["customer", "customer name", "client", "bill to", "buyer", "sold to"],
    "currency": ["currency", "ccy", "currency code"],
    "subtotal": ["subtotal", "sub total", "sub-total", "invoice subtotal", "net amount", "net total", "amount before tax"],
    "tax": ["tax", "tax amount", "vat", "vat amount", "gst", "sales tax", "total tax", "invoice tax"],
    "tax_rate": ["tax rate", "vat rate", "gst rate", "tax %"],
    "discount": ["discount", "discount amount", "invoice discount"],
    "shipping": ["shipping", "freight", "delivery", "shipping cost", "invoice shipping"],
    "other_charges": ["other charges", "fees", "surcharge"],
    "total": ["total", "grand total", "total amount", "amount due", "invoice total", "total due", "gross amount"],
}
LINE_SYNONYMS: dict[str, list[str]] = {
    "description": ["description", "item", "item description", "product", "service", "details", "particulars"],
    "quantity": ["quantity", "qty", "units", "hours"],
    "unit_price": ["unit price", "price", "rate", "unit cost", "price per unit"],
    "amount": ["amount", "line total", "total", "line amount", "net", "extended price"],
    "tax": ["tax", "vat", "line tax"],
}


def _norm(label: str) -> str:
    return re.sub(r"[^a-z0-9#% ]", " ", str(label).lower()).strip().replace("  ", " ")


def _match(label: str, table: dict[str, list[str]]) -> str | None:
    key = " ".join(_norm(label).split())
    for canonical, names in table.items():
        if key in names:
            return canonical
    return None


def _field(value: Any, evidence: str) -> RawField:
    text = _cell_str(value)
    if not text:
        return RawField()
    return RawField(value=text, evidence=evidence[:200], page=None, confidence=0.95)


def _map_header(header: list[str], table: dict[str, list[str]]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for i, h in enumerate(header):
        canonical = _match(h, table)
        if canonical and canonical not in mapping:
            mapping[canonical] = i
    return mapping


def extract_from_sheets(sheets: list[TableSheet], *, sheet_pages: dict[str, int] | None = None) -> list[RawExtraction]:
    sheet_pages = sheet_pages or {}
    form = RawExtraction(document_type="invoice")
    form_hits = 0
    ledgers: list[RawExtraction] = []
    line_items: list[RawLineItem] = []

    for sheet in sheets:
        page = sheet_pages.get(sheet.name)
        for label, value in sheet.key_values.items():
            canonical = _match(label, SYNONYMS)
            if canonical and getattr(form, canonical).value is None:
                f = _field(value, f"Sheet '{sheet.name}': {label} = {_cell_str(value)}")
                f.page = page
                if f.value is not None:
                    setattr(form, canonical, f)
                    form_hits += 1
        if not sheet.header:
            continue
        line_map = _map_header(sheet.header, LINE_SYNONYMS)
        inv_map = _map_header(sheet.header, SYNONYMS)
        is_line_table = "description" in line_map and ("amount" in line_map or "unit_price" in line_map)
        is_ledger = "invoice_number" in inv_map and not is_line_table and ("total" in inv_map or "subtotal" in inv_map)
        # invoice-level columns repeated on every line row (denormalised export)
        header_cols = {k: i for k, i in inv_map.items() if i not in line_map.values()}
        if is_line_table and "invoice_number" in header_cols:
            groups: dict[str, RawExtraction] = {}
            for r_idx, row in enumerate(sheet.rows, start=2):
                number = _cell_str(row[header_cols["invoice_number"]]) if header_cols["invoice_number"] < len(row) else ""
                if not number:
                    continue
                rec = groups.get(number)
                if rec is None:
                    rec = RawExtraction(document_type="invoice")
                    for canonical, col in header_cols.items():
                        value = row[col] if col < len(row) else None
                        f = _field(value, f"Sheet '{sheet.name}' row {r_idx}, column '{sheet.header[col]}'")
                        f.page = page
                        if f.value is not None:
                            setattr(rec, canonical, f)
                    groups[number] = rec
                cells = {k: row[i] if i < len(row) else None for k, i in line_map.items()}
                rec.line_items.append(RawLineItem(
                    description=_cell_str(cells.get("description")) or None,
                    quantity=_cell_str(cells.get("quantity")) or None,
                    unit_price=_cell_str(cells.get("unit_price")) or None,
                    amount=_cell_str(cells.get("amount")) or None,
                    tax=_cell_str(cells.get("tax")) or None,
                    page=page, evidence=f"Sheet '{sheet.name}' row {r_idx}"))
            ledgers.extend(groups.values())
            continue
        if is_line_table:
            for r_idx, row in enumerate(sheet.rows, start=2):
                cells = {k: row[i] if i < len(row) else None for k, i in line_map.items()}
                if not any(_cell_str(v) for v in cells.values()):
                    continue
                desc = _cell_str(cells.get("description"))
                if desc.lower() in ("subtotal", "total", "tax", "grand total"):
                    continue
                line_items.append(
                    RawLineItem(
                        description=desc or None,
                        quantity=_cell_str(cells.get("quantity")) or None,
                        unit_price=_cell_str(cells.get("unit_price")) or None,
                        amount=_cell_str(cells.get("amount")) or None,
                        tax=_cell_str(cells.get("tax")) or None,
                        page=page,
                        evidence=f"Sheet '{sheet.name}' row {r_idx}",
                    )
                )
        elif is_ledger:
            for r_idx, row in enumerate(sheet.rows, start=2):
                rec = RawExtraction(document_type="invoice")
                filled = 0
                for canonical, col in inv_map.items():
                    value = row[col] if col < len(row) else None
                    f = _field(value, f"Sheet '{sheet.name}' row {r_idx}, column '{sheet.header[col]}'")
                    f.page = page
                    if f.value is not None:
                        setattr(rec, canonical, f)
                        filled += 1
                if filled >= 2 and rec.invoice_number.value:
                    ledgers.append(rec)

    if form_hits >= 2:
        form.line_items = line_items
        return [form] + ledgers
    if ledgers:
        return ledgers
    if line_items:
        form.line_items = line_items
        form.warnings.append("Line items found but no invoice header fields")
        return [form]
    return []
