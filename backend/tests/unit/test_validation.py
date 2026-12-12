from datetime import date
from decimal import Decimal as D

from app.validation.engine import InvoiceView, LineView, ValidationEngine


def view(**kw) -> InvoiceView:
    base = dict(document_type="invoice", invoice_number="INV-1", invoice_date=date(2024, 5, 1), supplier_name="Acme",
                currency="USD", subtotal=D("100.00"), tax=D("10.00"), tax_rate=D("10"), total=D("110.00"),
                line_items=[LineView(1, "Widget", D("2"), D("50.00"), D("100.00"))])
    base.update(kw)
    return InvoiceView(**base)


def rules(report):
    return {i.rule_id for i in report.issues}


def test_valid_invoice_passes():
    r = ValidationEngine().validate(view(), today=date(2025, 1, 1))
    assert r.status == "PASS", r.issues
    assert r.composition.startswith("subtotal")


def test_total_mismatch_reports_expected_actual_difference():
    r = ValidationEngine().validate(view(total=D("125.00")), today=date(2025, 1, 1))
    assert r.status == "FAIL"
    issue = next(i for i in r.issues if i.rule_id == "TOTAL_MISMATCH")
    assert (issue.expected, issue.actual, issue.difference) == ("110.00", "125.00", "15.00")
    assert issue.severity == "ERROR" and issue.field == "total" and issue.explanation


def test_tax_mismatch():
    r = ValidationEngine().validate(view(tax=D("12.00"), total=D("112.00")), today=date(2025, 1, 1))
    assert "TAX_MISMATCH" in rules(r)


def test_discount_and_shipping_are_explicit_components():
    v = view(subtotal=D("100.00"), discount=D("10.00"), shipping=D("5.00"), tax=D("9.00"), total=D("104.00"))
    r = ValidationEngine().validate(v, today=date(2025, 1, 1))
    assert "TOTAL_MISMATCH" not in rules(r) and "TAX_MISMATCH" not in rules(r)


def test_tax_inclusive_pricing_accepted():
    v = view(subtotal=D("110.00"), tax=D("10.00"), tax_rate=None, total=D("110.00"),
             line_items=[LineView(1, "Widget", D("1"), D("110.00"), D("110.00"))])
    r = ValidationEngine().validate(v, today=date(2025, 1, 1))
    assert "TOTAL_MISMATCH" not in rules(r)
    assert "inclusive" in r.composition


def test_rounding_tolerance():
    r = ValidationEngine().validate(view(total=D("110.01")), today=date(2025, 1, 1))
    assert "TOTAL_MISMATCH" not in rules(r)


def test_line_item_and_subtotal_mismatch():
    v = view(line_items=[LineView(1, "Widget", D("2"), D("50.00"), D("125.00"))])
    r = ValidationEngine().validate(v, today=date(2025, 1, 1))
    assert {"LINE_AMOUNT_MISMATCH", "SUBTOTAL_MISMATCH"} <= rules(r)


def test_negative_quantity_and_amount():
    v = view(total=D("-5.00"), line_items=[LineView(1, "W", D("-1"), D("5"), D("-5"))])
    r = ValidationEngine().validate(v, today=date(2025, 1, 1))
    assert {"NEGATIVE_QUANTITY", "NEGATIVE_AMOUNT"} <= rules(r)


def test_credit_note_allows_negatives():
    v = view(document_type="credit_note", subtotal=D("-100"), tax=D("-10"), total=D("-110"), tax_rate=None,
             line_items=[LineView(1, "Refund", D("-2"), D("50"), D("-100"))])
    r = ValidationEngine().validate(v, today=date(2025, 1, 1))
    assert not {"NEGATIVE_QUANTITY", "NEGATIVE_AMOUNT"} & rules(r)


def test_missing_required_fields_need_review():
    r = ValidationEngine().validate(view(invoice_number=None, invoice_date=None, supplier_name=None), today=date(2025, 1, 1))
    assert {"MISSING_INVOICE_NUMBER", "MISSING_INVOICE_DATE", "MISSING_SUPPLIER_NAME"} <= rules(r)
    assert r.status == "NEEDS_REVIEW"


def test_receipt_does_not_require_invoice_number():
    r = ValidationEngine().validate(view(document_type="receipt", invoice_number=None), today=date(2025, 1, 1))
    assert "MISSING_INVOICE_NUMBER" not in rules(r)


def test_future_date_and_missing_currency_warn():
    r = ValidationEngine().validate(view(invoice_date=date(2030, 1, 1), currency=None), today=date(2025, 1, 1))
    assert {"DATE_IN_FUTURE", "MISSING_CURRENCY"} <= rules(r)


def test_no_subtotal_is_not_comparable_not_fail():
    r = ValidationEngine().validate(view(subtotal=None, tax=None, tax_rate=None, line_items=[]), today=date(2025, 1, 1))
    assert "TOTAL_NOT_VERIFIABLE" in rules(r)
    assert r.status == "PASS"


def test_ungrounded_values_force_review_until_human_verified():
    r = ValidationEngine().validate(view(ungrounded_fields=["total"]), today=date(2025, 1, 1))
    assert r.status == "NEEDS_REVIEW" and "UNGROUNDED_VALUE" in rules(r)
    r2 = ValidationEngine().validate(view(ungrounded_fields=["total"], human_verified_fields=["total"]), today=date(2025, 1, 1))
    assert "UNGROUNDED_VALUE" not in rules(r2)


def test_default_tolerance_does_not_hide_ten_unit_gap_on_large_total():
    """A 10.00 difference on ~13k (0.077%) is a real discrepancy, not rounding."""
    from decimal import Decimal

    from app.validation.engine import InvoiceView, ValidationEngine

    inv = InvoiceView(invoice_number="X", invoice_date=None, supplier_name="S", currency="EUR",
                      subtotal=Decimal("10807.50"), tax=Decimal("2161.50"), total=Decimal("12979.00"))
    rules = {i.rule_id for i in ValidationEngine().validate(inv).issues}
    assert "TOTAL_MISMATCH" in rules
