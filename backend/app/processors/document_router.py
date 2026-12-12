"""Route a file to the right processor and classify the document."""
from __future__ import annotations

from app.processors.base import ProcessedDocument, ProcessingError
from app.processors.classifier import classify
from app.processors.csv_processor import process_csv
from app.processors.excel_processor import process_excel
from app.processors.image_processor import process_image
from app.processors.pdf_processor import PageCallback as PageCallbackType
from app.processors.pdf_processor import process_pdf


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
    """Document class label (invoice | receipt | statement | ledger | unknown).

    Thin compatibility wrapper around :func:`app.processors.classifier.classify`,
    which also returns the scored evidence.
    """
    return classify(processed).label
