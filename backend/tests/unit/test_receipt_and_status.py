"""Receipt rules, document classifier, field status and hybrid merge."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.extraction.invoice_extractor import merge_hybrid
from app.extraction.receipt import ReceiptExtractor, parse_receipt_row
from app.extraction.schemas import NormalizedInvoice
from app.processors.base import PageResult, ProcessedDocument
from app.processors.classifier import classify
from app.services.field_status import compute_field_status
from app.validation.engine import InvoiceView, Issue

TODAY = date(2024, 6, 1)


def _receipt(text: str):
    return ReceiptExtractor().extract([(1, text)], today=TODAY)


# --------------------------------------------------------------------------- line rows
def test_row_description_amount():
    item = parse_receipt_row("REAL GANACHE 16,500")
    assert item and item.description == "REAL GANACHE" and item.amount == "16,500" and item.quantity is None


def test_row_leading_quantity():
    item = parse_receipt_row("1 EGG TART 13,000")
    assert item and item.quantity == "1" and item.description == "EGG TART" and item.amount == "13,000"


def test_row_trailing_quantity_and_unit_price():
    item = parse_receipt_row("Kopi Susu Kolonel 2 23.000 46.000")
    assert item and item.quantity == "2" and item.unit_price == "23.000" and item.amount == "46.000"
    assert item.description == "Kopi Susu Kolonel"


def test_row_rejects_noise_and_non_rows():
    assert parse_receipt_row("~~ ,; ' 12.00") is None          # photo-background noise
    assert parse_receipt_row("TABLE 12") is None                # no amount
    assert parse_receipt_row("COLA 5.00 extra text") is None    # amount must be right-most


def test_line_items_stop_at_totals_and_skip_summary_rows():
    raw = _receipt("CAFE BARU\n1 Nasi Goreng 25,000\nEs Teh 8,000\nSubtotal 33,000\nTax 3,300\nTotal 36,300\nCash 50,000\n")
    assert [li.description for li in raw.line_items] == ["Nasi Goreng", "Es Teh"]


# --------------------------------------------------------------------------- totals
def test_total_takes_first_amount_after_label_not_last_on_line():
    raw = _receipt("SHOP SDN BHD\nTotal: 80.91 0.00\nCash 100.00\nChange 19.09\n")
    assert raw.total.value == "80.91"


def test_total_ignores_includes_gst_and_rounding_lines():
    text = "KEDAI ABC\nITEM A 10.00\nTOTAL INCLUDES 6% GST 1.81\nROUNDING ADJ 0.01\nTOTAL 32.00\nCASH 50.00\nCHANGE 18.00\n"
    assert _receipt(text).total.value == "32.00"


def test_total_is_not_largest_number():
    # the cash tendered is the largest amount on the receipt, but it is not the total
    raw = _receipt("MINI MART\nBREAD 4.50\nTOTAL 4.50\nCASH 100.00\nCHANGE 95.50\n")
    assert raw.total.value == "4.50"
    assert raw.total.confidence and raw.total.confidence >= 0.6


def test_total_ambiguity_is_reported_not_hidden():
    raw = _receipt("STORE\nTOTAL 10.00\nTOTAL 12.00\n")
    assert raw.total.confidence is not None and raw.total.confidence <= 0.45
    assert any("ambiguous" in w for w in raw.warnings)


def test_total_derived_from_payment_when_no_label():
    raw = _receipt("STALL\nMEE 5.00\nCASH 10.00\nCHANGE 5.00\n")
    assert raw.total.value is not None and Decimal(raw.total.value) == Decimal("5.00")


# --------------------------------------------------------------------------- merchant / date
def test_merchant_prefers_business_line_over_lowercase_stamp_and_registration():
    raw = _receipt("tan woon yann\nBOOK TA .K (TAMAN DAYA) SDN BHD\n(789417-W)\nNO.5 JALAN DAYA\n")
    assert raw.supplier_name.value == "BOOK TA .K (TAMAN DAYA) SDN BHD"


def test_date_prefers_labelled_line_with_time():
    raw = _receipt("SHOP\nPromo valid until 31/12/2023\nDate: 15/01/2018 10:32\n")
    assert raw.invoice_date.value and "15/01/2018" in raw.invoice_date.value


# --------------------------------------------------------------------------- classifier
def _doc(text: str, pages: int = 1) -> ProcessedDocument:
    return ProcessedDocument("image", pages, [PageResult(1, text, "ocr", 80.0)])


def test_classifier_records_evidence():
    c = classify(_doc("WELCOME\nCashier: Ali\nTOTAL 10.00\nCASH 20.00\nCHANGE 10.00\nThank you"))
    assert c.label == "receipt" and "cashier" in c.evidence["receipt"] and "cash_change" in c.evidence["receipt"]


def test_classifier_invoice_and_unknown():
    assert classify(_doc("INVOICE\nBill To: ACME\nDue Date: 2024-01-01\nPayment terms: Net 30")).label == "invoice"
    assert classify(_doc("hello world")).label == "unknown"
    # a negated mention is not evidence
    assert classify(_doc("This memo is not a real invoice.")).label == "unknown"


# --------------------------------------------------------------------------- field status
def test_field_status_signals():
    view = InvoiceView(invoice_number="A1", supplier_name="ACME", total=Decimal("10"), subtotal=Decimal("9"),
                       field_confidence={"invoice_number": 0.9, "supplier_name": 0.4, "total": 0.9, "subtotal": 0.9},
                       field_evidence={"total": {"page": 2}}, ungrounded_fields=[], ambiguous_fields=[],
                       human_verified_fields=[])
    issues = [Issue("SUBTOTAL_MISMATCH", "ERROR", "FAIL", "subtotal", "x")]
    st = compute_field_status(view, issues, {"low_confidence_pages": [2], "conflicts": {}})
    assert st["invoice_number"]["status"] == "AUTO_ACCEPTED"
    assert st["supplier_name"]["status"] == "NEEDS_REVIEW"
    assert st["total"]["status"] == "NEEDS_REVIEW" and "low_ocr_confidence_page_2" in st["total"]["reasons"]
    assert st["subtotal"]["status"] == "NEEDS_REVIEW" and "rule:SUBTOTAL_MISMATCH" in st["subtotal"]["reasons"]
    assert st["invoice_date"]["status"] == "MISSING"
    st2 = compute_field_status(view, [], {"conflicts": {"total": {"rules": "10", "llm": "12"}},
                                          "human_verified_fields": ["supplier_name"]})
    assert st2["total"]["status"] == "CONFLICTED"
    assert st2["supplier_name"]["status"] == "AUTO_ACCEPTED"


# --------------------------------------------------------------------------- hybrid merge
def test_hybrid_merge_marks_conflicts_and_fills_grounded_gaps():
    rules = NormalizedInvoice(total=Decimal("10.00"), supplier_name="ACME SDN BHD", missing_fields=["invoice_number"])
    llm = NormalizedInvoice(total=Decimal("12.00"), supplier_name="Acme Sdn Bhd", invoice_number="INV-9",
                            ungrounded_fields=[], field_confidence={"invoice_number": 0.99})
    merge_hybrid(rules, llm)
    assert rules.total == Decimal("10.00") and rules.conflicts["total"]["llm"] == "12.00"
    assert "supplier_name" not in rules.conflicts
    assert rules.invoice_number == "INV-9" and rules.field_confidence["invoice_number"] <= 0.6
    assert "invoice_number" not in rules.missing_fields


def test_hybrid_merge_rejects_ungrounded_llm_value():
    rules = NormalizedInvoice()
    llm = NormalizedInvoice(customer_name="Invented Ltd", ungrounded_fields=["customer_name"])
    merge_hybrid(rules, llm)
    assert rules.customer_name is None


def test_total_label_that_includes_currency_prefix():
    # "Total Rp" is one label; the amount after it must still be found (CORD development regression)
    assert Decimal(_receipt("RESTO\nNasi 39.000\nTotal Rp. 39.000 Cash Rp. 50.000\n").total.value.split()[-1].replace(".", "")) == Decimal("39000")
    assert _receipt("KOPI\nTotal Rp 39.600\n").total.value is not None


def test_sst_line_is_not_a_line_item():
    # Malaysian sales tax (SST) is a tax line, not a purchased item. With two-line item rows (description,
    # then "qty x price amount") the SST row was the only "item" left, which raised a false SUBTOTAL_MISMATCH.
    raw = _receipt("SHOP SDN BHD\nFRESH MILK 1L\n  2 x 6.90 13.80\nSUBTOTAL 13.80\nSST 6% 0.83\nTOTAL 14.63\n")
    assert all("SST" not in (li.description or "") for li in raw.line_items)
