from decimal import Decimal

import pytest

from app.extraction.invoice_extractor import InvoiceExtractor, select_relevant_pages
from app.processors.base import ProcessingError
from app.processors.csv_processor import process_csv
from app.processors.document_router import classify_document, process_document
from app.processors.excel_processor import process_excel
from app.processors.image_processor import process_image
from app.processors.pdf_processor import process_pdf
from tests import factories as F
from tests.conftest import requires_tesseract


def extract(processed):
    return InvoiceExtractor().extract(processed).invoices[0]


@pytest.mark.parametrize("layout", ["classic", "modern", "european", "compact"])
def test_digital_pdf_all_layouts(layout):
    gt = F.invoice(3, layout=layout)
    p = process_pdf(F.pdf_bytes(gt))
    assert p.page_count == 1 and p.pages[0].source == "digital" and not p.is_scanned
    inv = extract(p)
    assert inv.invoice_number == gt.invoice_number
    assert inv.invoice_date.isoformat() == gt.invoice_date
    assert inv.supplier_name == gt.supplier_name
    assert inv.customer_name == gt.customer_name
    assert inv.currency == gt.currency
    assert inv.total == Decimal(gt.total) and inv.subtotal == Decimal(gt.subtotal) and inv.tax == Decimal(gt.tax)
    assert len(inv.line_items) == len(gt.line_items)
    assert inv.ungrounded_fields == []


def test_multipage_pdf_line_items_across_pages():
    gt = F.invoice(4)
    gt.line_items = gt.line_items * 12  # forces several pages
    p = process_pdf(F.pdf_bytes(gt))
    assert p.page_count >= 2
    assert classify_document(p) == "invoice"
    assert [x.page_number for x in p.pages] == list(range(1, p.page_count + 1))


@requires_tesseract
def test_scanned_pdf_uses_ocr():
    gt = F.invoice(5, layout="classic")
    p = process_pdf(F.scanned_pdf_bytes(gt))
    assert p.is_scanned and p.pages[0].source == "ocr:tesseract"
    assert p.pages[0].ocr_confidence and p.pages[0].ocr_confidence > 60
    inv = extract(p)
    assert inv.total == Decimal(gt.total)


@requires_tesseract
def test_image_ocr_and_rotation_correction():
    gt = F.invoice(6, layout="modern")
    for data in (F.image_bytes(gt, "PNG"), F.image_bytes(gt, "JPEG", rotate=90)):
        p = process_image(data)
        assert p.pages[0].source.startswith("ocr:")
        assert extract(p).total == Decimal(gt.total)


def test_xlsx_multisheet_with_hidden_formula_sheet():
    gt = F.invoice(7)
    p = process_excel(F.xlsx_bytes(gt, two_sheets=True), "xlsx")
    names = [s.name for s in p.sheets]
    assert names == ["Summary", "Line Items", "Checks"]
    assert p.sheets[2].hidden and p.sheets[2].formulas
    assert any("no cached value" in w for w in p.warnings)  # formulas are reported, never evaluated
    inv = extract(p)
    assert inv.invoice_number == gt.invoice_number and inv.total == Decimal(gt.total)
    assert len(inv.line_items) == len(gt.line_items)


def test_xls_legacy_workbook():
    gt = F.invoice(8)
    p = process_excel(F.xls_bytes(gt), "xls")
    inv = extract(p)
    assert inv.invoice_number == gt.invoice_number
    assert inv.invoice_date.isoformat() == gt.invoice_date
    assert inv.total == Decimal(gt.total)


@pytest.mark.parametrize("encoding,delimiter", [("utf-8", ","), ("utf-8-sig", ";"), ("cp1252", "\t")])
def test_csv_encodings_and_delimiters(encoding, delimiter):
    gt = F.invoice(9)
    p = process_csv(F.csv_bytes(gt, encoding=encoding, delimiter=delimiter))
    assert p.metadata["delimiter"] == delimiter
    inv = extract(p)
    assert inv.invoice_number == gt.invoice_number and inv.total == Decimal(gt.total)


def test_csv_empty_and_header_only():
    with pytest.raises(ProcessingError):
        process_csv(b"   ")
    p = process_csv(b"a,b,c\n")
    assert p.sheets[0].header == ["a", "b", "c"] and p.sheets[0].rows == []


@pytest.mark.parametrize("ftype,data", [
    ("pdf", b"%PDF-1.4 garbage"), ("image", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50), ("xlsx", b"PK\x03\x04 broken"),
    ("xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 broken"),
])
def test_corrupted_files_raise_processing_error(ftype, data):
    with pytest.raises(ProcessingError):
        process_document(data, ftype)


def test_truncated_pdf_raises_or_isolates_pages():
    data = F.pdf_bytes(F.invoice(10))
    try:
        p = process_pdf(data[: len(data) // 3])
    except ProcessingError:
        return
    assert all(page.error or page.text is not None for page in p.pages)


def test_relevant_page_selection_bounds_llm_input():
    pages = [(i, "transaction annex row " * 50) for i in range(1, 1001)]
    pages[0] = (1, "INVOICE Invoice No: X-1 Total 100.00")
    pages[499] = (500, "Subtotal 90.00 Tax 10.00 Total 100.00 amount due")
    chosen, truncated = select_relevant_pages(pages, max_pages=6, max_chars=24000)
    nums = [n for n, _ in chosen]
    assert truncated and 1 in nums and 1000 in nums and 500 in nums and len(nums) <= 6
    assert sum(len(t) for _, t in chosen) <= 24000
