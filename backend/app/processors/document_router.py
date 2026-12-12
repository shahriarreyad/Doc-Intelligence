"""Route a file to the right processor and classify the document."""
from __future__ import annotations

import re

from app.processors.base import ProcessedDocument, ProcessingError
from app.processors.csv_processor import process_csv
from app.processors.excel_processor import process_excel
from app.processors.image_processor import process_image
from app.processors.pdf_processor import PageCallback as PageCallbackType
from app.processors.pdf_processor import process_pdf

_RECEIPT_HINTS = re.compile(r"\b(receipt|cashier|change due|thank you for (shopping|your purchase)|tender|pos\b|gst reg)", re.I)
_INVOICE_HINTS = re.compile(r"\b(invoice|bill to|tax invoice|due date|invoice no|inv[-#\s]?\d)", re.I)


def process_document(data: bytes, file_type: str, on_page: PageCallbackType | None = None) -> ProcessedDocument:
    if file_type == "pdf":
        return process_pdf(data, on_page=on_page)
    if file_type == "image":
        return process_image(data)
    if file_type in ("xlsx", "xls"):
        return process_excel(data, file_type)
    if file_type == "csv":
        return process_csv(data)
    raise ProcessingError(f"Unsupported file type: {file_type}")


def classify_document(processed: ProcessedDocument) -> str:
    """Very light rule-based classification: invoice | receipt | ledger | unknown."""
    if processed.sheets:
        rows = sum(len(s.rows) for s in processed.sheets)
        has_invoice_col = any(
            any("invoice" in h.lower() for h in s.header) for s in processed.sheets
        )
        if has_invoice_col and rows > 1 and not any(s.key_values for s in processed.sheets):
            return "ledger"
    head = " ".join(p.text for p in processed.pages[:3])[:8000]
    head = re.sub(r"\bnot\s+(?:a|an)\s+(?:real\s+|valid\s+)?(?:invoice|receipt)\b", " ", head, flags=re.I)
    inv = len(_INVOICE_HINTS.findall(head))
    rec = len(_RECEIPT_HINTS.findall(head))
    if inv == 0 and rec == 0:
        return "invoice" if processed.sheets else "unknown"
    return "receipt" if rec > inv else "invoice"
