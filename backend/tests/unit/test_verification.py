from datetime import date
from decimal import Decimal as D

from app.validation.engine import InvoiceView, LineView
from app.verification.engine import VerificationEngine, comparison_type_for


def inv(**kw) -> InvoiceView:
    base = dict(document_type="invoice", invoice_number="INV-2024-001", invoice_date=date(2024, 12, 3),
                supplier_name="Northwind Analytics Ltd", customer_name="Acme", currency="USD", subtotal=D("100"),
                tax=D("10"), total=D("110"), line_items=[LineView(1, "Laptop", D("1"), D("100"), D("100"))])
    base.update(kw)
    return InvoiceView(**base)


def test_pdf_pdf_duplicate():
    r = VerificationEngine().compare(inv(), inv(supplier_name="NORTHWIND ANALYTICS"))
    assert r.status == "MATCH" and r.relationship == "duplicate"
    assert "total" in r.matched_fields and not r.requires_review


def test_pdf_excel_total_mismatch_with_difference():
    r = VerificationEngine().compare(inv(), inv(total=D("10.01"), invoice_number="inv 2024 001"),
                                     source_file_type="pdf", target_file_type="xlsx")
    assert r.comparison_type == "pdf_excel"
    assert r.status == "MISMATCH" and r.requires_review and r.relationship == "discrepancy"
    diff = next(d for d in r.summary()["differences"] if d["field"] == "total")
    assert diff["difference"] == "-99.99"


def test_conflicting_invoice():
    r = VerificationEngine().compare(inv(), inv(total=D("150")))
    assert r.relationship == "conflict"


def test_different_invoice_numbers_not_comparable():
    r = VerificationEngine().compare(inv(), inv(invoice_number="INV-999"))
    assert r.status == "NOT_COMPARABLE" and not r.anchored


def test_receipt_missing_fields_are_not_mismatches():
    receipt = inv(document_type="receipt", invoice_number=None, customer_name=None, subtotal=None, tax=None, line_items=[])
    r = VerificationEngine().compare(inv(), receipt, source_class="invoice", target_class="receipt")
    assert r.comparison_type == "invoice_receipt"
    assert r.anchored and r.status == "MATCH"
    cust = next(f for f in r.field_results if f.field == "customer_name")
    assert cust.status == "NOT_COMPARABLE" and "receipt" in cust.explanation.lower()


def test_currency_conflict_blocks_amount_comparison():
    r = VerificationEngine().compare(inv(), inv(currency="EUR", total=D("101")))
    total = next(f for f in r.field_results if f.field == "total")
    assert total.status == "NOT_COMPARABLE"
    assert "currency" in r.mismatched_fields


def test_line_item_mismatch_detected():
    r = VerificationEngine().compare(inv(), inv(line_items=[LineView(1, "Laptop", D("1"), D("120"), D("120"))]))
    assert "line_items[1].amount" in r.mismatched_fields


def test_comparison_types():
    assert comparison_type_for("pdf", "image", "invoice", "invoice") == "pdf_pdf"
    assert comparison_type_for("pdf", "csv", "invoice", "ledger") == "pdf_excel"
    assert comparison_type_for("xlsx", "csv", None, None) == "excel_excel"
