"""Deterministic financial validation (no LLM arithmetic; Decimal only).

The total check does not assume ``subtotal + tax = total``. It builds the
expected total from every component that is present
(``subtotal - discount + tax + shipping + other_charges``) and also accepts
well-known alternative compositions (tax-inclusive pricing, discount applied
after tax). Which composition matched is reported in the evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.core.config import get_settings
from app.extraction.normalization import money

FAIL, WARNING, NEEDS_REVIEW, NOT_COMPARABLE, PASS = "FAIL", "WARNING", "NEEDS_REVIEW", "NOT_COMPARABLE", "PASS"


@dataclass
class LineView:
    position: int
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    amount: Decimal | None
    tax: Decimal | None = None


@dataclass
class InvoiceView:
    document_type: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    tax_rate: Decimal | None = None
    discount: Decimal | None = None
    shipping: Decimal | None = None
    other_charges: Decimal | None = None
    total: Decimal | None = None
    line_items: list[LineView] = field(default_factory=list)
    field_evidence: dict[str, Any] = field(default_factory=dict)
    field_confidence: dict[str, float] = field(default_factory=dict)
    ungrounded_fields: list[str] = field(default_factory=list)
    ambiguous_fields: list[str] = field(default_factory=list)
    human_verified_fields: list[str] = field(default_factory=list)


@dataclass
class Issue:
    rule_id: str
    severity: str  # INFO | WARNING | ERROR
    status: str  # FAIL | WARNING | NEEDS_REVIEW | NOT_COMPARABLE
    field: str | None
    explanation: str
    expected: str | None = None
    actual: str | None = None
    difference: str | None = None
    evidence: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class ValidationReport:
    status: str
    issues: list[Issue]
    checks_run: list[str]
    composition: str | None = None

    @property
    def requires_review(self) -> bool:
        return self.status in (FAIL, NEEDS_REVIEW)


def _fmt(v: Decimal | None) -> str | None:
    q = money(v)
    return None if q is None else f"{q:.2f}"


class ValidationEngine:
    def __init__(self, tolerance: Decimal | None = None, relative_tolerance: Decimal | None = None):
        s = get_settings()
        self.tol = tolerance if tolerance is not None else Decimal(s.money_tolerance)
        self.rel = relative_tolerance if relative_tolerance is not None else Decimal(s.money_relative_tolerance)

    def _within(self, expected: Decimal, actual: Decimal) -> bool:
        allowed = max(self.tol, abs(expected) * self.rel)
        return abs(expected - actual) <= allowed

    def _ev(self, inv: InvoiceView, name: str) -> str | None:
        ev = inv.field_evidence.get(name)
        if isinstance(ev, dict):
            return ev.get("text")
        return ev

    # ------------------------------------------------------------------ main
    def validate(self, inv: InvoiceView, *, today: date | None = None) -> ValidationReport:
        issues: list[Issue] = []
        checks: list[str] = []
        today = today or date.today()
        is_receipt = inv.document_type == "receipt"
        is_credit = inv.document_type == "credit_note"

        # --- required fields --------------------------------------------------
        checks.append("required_fields")
        required = ["invoice_date", "supplier_name", "total"] + ([] if is_receipt else ["invoice_number"])
        for name in required:
            if getattr(inv, name) is None:
                issues.append(Issue(
                    f"MISSING_{name.upper()}", "ERROR", NEEDS_REVIEW, name,
                    f"Required field '{name}' was not found in the document",
                ))
        if inv.currency is None and any(getattr(inv, f) is not None for f in ("total", "subtotal")):
            issues.append(Issue("MISSING_CURRENCY", "WARNING", WARNING, "currency",
                                "No explicit currency evidence; amounts cannot be compared across currencies"))

        # --- dates -------------------------------------------------------------
        checks.append("date_validity")
        if inv.invoice_date is not None:
            if inv.invoice_date > today + timedelta(days=1):
                issues.append(Issue("DATE_IN_FUTURE", "WARNING", WARNING, "invoice_date",
                                    "Invoice date is in the future", actual=inv.invoice_date.isoformat(),
                                    evidence=self._ev(inv, "invoice_date")))
            if inv.invoice_date.year < 2000:
                issues.append(Issue("DATE_IMPLAUSIBLE", "WARNING", WARNING, "invoice_date",
                                    "Invoice date is before 2000", actual=inv.invoice_date.isoformat()))
        if "invoice_date" in inv.ambiguous_fields and "invoice_date" not in inv.human_verified_fields:
            issues.append(Issue("DATE_AMBIGUOUS", "WARNING", NEEDS_REVIEW, "invoice_date",
                                "Numeric date could be day/month or month/day; interpreted as day-first",
                                evidence=self._ev(inv, "invoice_date")))

        # --- amounts sign ------------------------------------------------------
        checks.append("amount_sign")
        for name in ("subtotal", "tax", "total", "shipping", "other_charges"):
            v = getattr(inv, name)
            if v is not None and v < 0 and not is_credit:
                issues.append(Issue("NEGATIVE_AMOUNT", "ERROR", FAIL, name, f"{name} is negative on a non-credit document",
                                    actual=_fmt(v), evidence=self._ev(inv, name)))

        # --- line items -------------------------------------------------------
        checks.append("line_items")
        for li in inv.line_items:
            label = f"line_items[{li.position}]"
            if li.quantity is not None and li.quantity < 0 and not is_credit:
                issues.append(Issue("NEGATIVE_QUANTITY", "ERROR", FAIL, f"{label}.quantity",
                                    f"Line {li.position} has a negative quantity", actual=str(li.quantity)))
            if li.amount is not None and li.amount < 0 and not is_credit and "discount" not in (li.description or "").lower():
                issues.append(Issue("NEGATIVE_LINE_AMOUNT", "WARNING", WARNING, f"{label}.amount",
                                    f"Line {li.position} has a negative amount", actual=_fmt(li.amount)))
            if li.quantity is not None and li.unit_price is not None and li.amount is not None:
                expected = li.quantity * li.unit_price
                if not self._within(expected, li.amount):
                    issues.append(Issue(
                        "LINE_AMOUNT_MISMATCH", "ERROR", FAIL, f"{label}.amount",
                        f"Line {li.position}: quantity x unit price does not equal the line amount",
                        expected=_fmt(expected), actual=_fmt(li.amount), difference=_fmt(li.amount - expected),
                        evidence=None,
                    ))

        amounts = [li.amount for li in inv.line_items]
        if inv.line_items and all(a is not None for a in amounts):
            checks.append("line_sum")
            line_sum = sum(amounts, Decimal("0"))  # type: ignore[arg-type]
            if inv.subtotal is not None:
                if not self._within(line_sum, inv.subtotal):
                    issues.append(Issue("SUBTOTAL_MISMATCH", "ERROR", FAIL, "subtotal",
                                        "Sum of line item amounts does not equal the subtotal",
                                        expected=_fmt(line_sum), actual=_fmt(inv.subtotal),
                                        difference=_fmt(inv.subtotal - line_sum), evidence=self._ev(inv, "subtotal")))
            elif inv.total is not None and inv.tax is None and not self._within(line_sum, inv.total):
                issues.append(Issue("LINE_SUM_TOTAL_MISMATCH", "WARNING", NEEDS_REVIEW, "total",
                                    "No subtotal printed and line items do not add up to the total",
                                    expected=_fmt(line_sum), actual=_fmt(inv.total), difference=_fmt(inv.total - line_sum)))

        # --- tax ---------------------------------------------------------------
        if inv.tax_rate is not None and inv.tax is not None and inv.subtotal is not None:
            checks.append("tax_rate")
            bases = [inv.subtotal]
            if inv.discount:
                bases.append(inv.subtotal - inv.discount)
            if inv.shipping:
                bases.append(inv.subtotal - (inv.discount or 0) + inv.shipping)
            expected_taxes = [b * inv.tax_rate / Decimal(100) for b in bases]
            if not any(self._within(money(t) or t, inv.tax) for t in expected_taxes):
                issues.append(Issue("TAX_MISMATCH", "ERROR", FAIL, "tax",
                                    f"Tax does not equal {inv.tax_rate}% of the taxable base",
                                    expected=_fmt(expected_taxes[-1 if inv.discount else 0]), actual=_fmt(inv.tax),
                                    difference=_fmt(inv.tax - expected_taxes[-1 if inv.discount else 0]),
                                    evidence=self._ev(inv, "tax")))

        # --- total -------------------------------------------------------------
        composition = None
        if inv.total is not None and inv.subtotal is not None:
            checks.append("total")
            sub, tax = inv.subtotal, inv.tax or Decimal(0)
            disc, ship, other = inv.discount or Decimal(0), inv.shipping or Decimal(0), inv.other_charges or Decimal(0)
            candidates = {
                "subtotal - discount + tax + shipping + other": sub - disc + tax + ship + other,
                "tax-inclusive subtotal (- discount + shipping + other)": sub - disc + ship + other,
                "discount applied after tax": sub + tax + ship + other - disc,
            }
            for name, expected in candidates.items():
                if self._within(expected, inv.total):
                    composition = name
                    break
            if composition is None:
                expected = candidates["subtotal - discount + tax + shipping + other"]
                issues.append(Issue(
                    "TOTAL_MISMATCH", "ERROR", FAIL, "total",
                    "Total does not equal subtotal - discount + tax + shipping + other charges",
                    expected=_fmt(expected), actual=_fmt(inv.total), difference=_fmt(inv.total - expected),
                    evidence=self._ev(inv, "total"),
                ))
        elif inv.total is not None:
            issues.append(Issue("TOTAL_NOT_VERIFIABLE", "INFO", NOT_COMPARABLE, "total",
                                "No subtotal available, so the total arithmetic cannot be verified"))

        # --- grounding / confidence -------------------------------------------
        checks.append("evidence_grounding")
        for name in inv.ungrounded_fields:
            if name in inv.human_verified_fields:
                continue
            issues.append(Issue("UNGROUNDED_VALUE", "WARNING", NEEDS_REVIEW, name,
                                f"Extracted value for '{name}' could not be located in the source text",
                                actual=str(getattr(inv, name, None)), evidence=self._ev(inv, name)))
        for name in ("invoice_number", "invoice_date", "supplier_name", "total"):
            conf = inv.field_confidence.get(name)
            if (conf is not None and conf < 0.5 and getattr(inv, name) is not None
                    and name not in inv.ungrounded_fields and name not in inv.human_verified_fields):
                issues.append(Issue("LOW_CONFIDENCE", "INFO", NEEDS_REVIEW, name,
                                    f"Low extraction confidence ({conf:.2f}) for '{name}'", actual=str(getattr(inv, name))))

        return ValidationReport(status=self.overall(issues), issues=issues, checks_run=checks, composition=composition)

    @staticmethod
    def overall(issues: list[Issue]) -> str:
        statuses = {i.status for i in issues}
        if FAIL in statuses:
            return FAIL
        if NEEDS_REVIEW in statuses:
            return NEEDS_REVIEW
        if WARNING in statuses:
            return WARNING
        return PASS
