"""Cross-document comparison and reconciliation (pure logic, no DB).

Matching strategy
-----------------
Two records are considered to describe the same transaction ("anchored") when
* their normalised invoice numbers are equal, or
* (no invoice number on one side) the supplier matches AND at least one of
  {date, total} matches.

Field semantics
---------------
* MATCH          - both values present and equal (money within tolerance,
                   names by fuzzy key >= 90).
* MISMATCH       - both present and different.
* NOT_COMPARABLE - missing on one or both sides, or amounts in different
                   currencies. A field that one document type is not expected
                   to carry (e.g. customer on a receipt) is never a mismatch.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz

from app.core.config import get_settings
from app.extraction.normalization import invoice_number_key, money, party_key
from app.validation.engine import InvoiceView

MATCH, MISMATCH, NOT_COMPARABLE, NEEDS_REVIEW = "MATCH", "MISMATCH", "NOT_COMPARABLE", "NEEDS_REVIEW"
DOCUMENT_TYPES = {"pdf", "image"}
SHEET_TYPES = {"xlsx", "xls", "csv"}


@dataclass
class FieldResult:
    field: str
    status: str
    source_value: str | None
    target_value: str | None
    difference: str | None = None
    explanation: str | None = None


@dataclass
class ComparisonReport:
    comparison_type: str
    status: str
    relationship: str | None
    match_strategy: str
    anchored: bool
    field_results: list[FieldResult] = field(default_factory=list)
    similarity: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def matched_fields(self) -> list[str]:
        return [r.field for r in self.field_results if r.status == MATCH]

    @property
    def mismatched_fields(self) -> list[str]:
        return [r.field for r in self.field_results if r.status == MISMATCH]

    @property
    def requires_review(self) -> bool:
        return self.status in (MISMATCH, NEEDS_REVIEW)

    def summary(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "comparison_type": self.comparison_type,
            "relationship": self.relationship,
            "match_strategy": self.match_strategy,
            "matched_fields": self.matched_fields,
            "mismatched_fields": self.mismatched_fields,
            "not_comparable_fields": [r.field for r in self.field_results if r.status == NOT_COMPARABLE],
            "differences": [
                {"field": r.field, "source": r.source_value, "target": r.target_value, "difference": r.difference}
                for r in self.field_results
                if r.status == MISMATCH
            ],
            "requires_review": self.requires_review,
            "similarity": self.similarity,
            "notes": self.notes,
        }


def comparison_type_for(src_file: str, tgt_file: str, src_class: str | None, tgt_class: str | None) -> str:
    classes = {src_class, tgt_class}
    if "receipt" in classes and classes & {"invoice", "ledger"}:
        return "invoice_receipt"
    if src_file in SHEET_TYPES and tgt_file in SHEET_TYPES:
        return "excel_excel"
    if src_file in SHEET_TYPES or tgt_file in SHEET_TYPES:
        return "pdf_excel"
    return "pdf_pdf"


def _s(v: object) -> str | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return f"{money(v):.2f}"
    if hasattr(v, "isoformat"):
        return v.isoformat()  # type: ignore[no-any-return]
    return str(v)


class VerificationEngine:
    def __init__(self) -> None:
        s = get_settings()
        self.tol = Decimal(s.money_tolerance)
        self.rel = Decimal(s.money_relative_tolerance)

    def _money_eq(self, a: Decimal, b: Decimal) -> bool:
        return abs(a - b) <= max(self.tol, abs(a) * self.rel)

    def anchor(self, a: InvoiceView, b: InvoiceView) -> tuple[bool, str]:
        ka, kb = invoice_number_key(a.invoice_number), invoice_number_key(b.invoice_number)
        if ka and kb:
            return (ka == kb, "invoice_number" if ka == kb else "invoice_number_differs")
        pa, pb = party_key(a.supplier_name), party_key(b.supplier_name)
        supplier_ok = bool(pa and pb and fuzz.token_set_ratio(pa, pb) >= 90)
        date_ok = a.invoice_date is not None and a.invoice_date == b.invoice_date
        total_ok = a.total is not None and b.total is not None and self._money_eq(a.total, b.total)
        if supplier_ok and (date_ok or total_ok):
            return True, "supplier+" + ("date" if date_ok else "") + ("+total" if total_ok else "")
        return False, "insufficient_identifiers"

    def compare(
        self,
        a: InvoiceView,
        b: InvoiceView,
        *,
        source_file_type: str = "pdf",
        target_file_type: str = "pdf",
        source_class: str | None = None,
        target_class: str | None = None,
        text_similarity: float | None = None,
    ) -> ComparisonReport:
        ctype = comparison_type_for(source_file_type, target_file_type, source_class, target_class)
        anchored, strategy = self.anchor(a, b)
        results: list[FieldResult] = []

        def add(name: str, status: str, sv: object, tv: object, diff: str | None = None, why: str | None = None) -> None:
            results.append(FieldResult(name, status, _s(sv), _s(tv), diff, why))

        # identifiers
        ka, kb = invoice_number_key(a.invoice_number), invoice_number_key(b.invoice_number)
        if ka and kb:
            add("invoice_number", MATCH if ka == kb else MISMATCH, a.invoice_number, b.invoice_number)
        else:
            add("invoice_number", NOT_COMPARABLE, a.invoice_number, b.invoice_number, why="Missing on one side")

        for name in ("supplier_name", "customer_name"):
            va, vb = getattr(a, name), getattr(b, name)
            pa, pb = party_key(va), party_key(vb)
            if pa and pb:
                score = fuzz.token_set_ratio(pa, pb)
                add(name, MATCH if score >= 90 else MISMATCH, va, vb, why=f"name similarity {score:.0f}")
            else:
                why = "Not expected on receipts" if (name == "customer_name" and ctype == "invoice_receipt") else "Missing on one side"
                add(name, NOT_COMPARABLE, va, vb, why=why)

        if a.invoice_date and b.invoice_date:
            diff_days = (b.invoice_date - a.invoice_date).days
            add("invoice_date", MATCH if diff_days == 0 else MISMATCH, a.invoice_date, b.invoice_date,
                None if diff_days == 0 else f"{diff_days:+d} days")
        else:
            add("invoice_date", NOT_COMPARABLE, a.invoice_date, b.invoice_date, why="Missing on one side")

        currency_conflict = bool(a.currency and b.currency and a.currency != b.currency)
        if a.currency and b.currency:
            add("currency", MISMATCH if currency_conflict else MATCH, a.currency, b.currency)
        else:
            add("currency", NOT_COMPARABLE, a.currency, b.currency, why="Missing on one side")

        for name in ("subtotal", "tax", "discount", "shipping", "total"):
            va, vb = getattr(a, name), getattr(b, name)
            if va is None or vb is None:
                if va is None and vb is None:
                    continue
                add(name, NOT_COMPARABLE, va, vb, why="Missing on one side")
            elif currency_conflict:
                add(name, NOT_COMPARABLE, va, vb, why="Different currencies")
            elif self._money_eq(va, vb):
                add(name, MATCH, va, vb)
            else:
                add(name, MISMATCH, va, vb, f"{money(vb - va):+.2f}")

        results.extend(self._compare_lines(a, b, currency_conflict))

        notes: list[str] = []
        comparable_money = [r for r in results if r.field in ("subtotal", "tax", "total") and r.status != NOT_COMPARABLE]
        mismatches = [r for r in results if r.status == MISMATCH]
        if not anchored:
            status = NOT_COMPARABLE
            notes.append("Documents could not be linked to the same transaction (" + strategy + ")")
        elif mismatches:
            status = MISMATCH
        elif not comparable_money:
            status = NEEDS_REVIEW
            notes.append("Linked by identifiers, but no shared financial fields could be compared")
        else:
            status = MATCH

        relationship = self._relationship(status, anchored, ctype, mismatches, text_similarity)
        return ComparisonReport(ctype, status, relationship, strategy, anchored, results, text_similarity, notes)

    def _relationship(self, status: str, anchored: bool, ctype: str, mismatches: list[FieldResult],
                      similarity: float | None) -> str | None:
        threshold = get_settings().near_duplicate_threshold
        if ctype in ("pdf_pdf", "excel_excel"):
            if anchored and status == MATCH:
                return "duplicate"
            if anchored and status == MISMATCH:
                return "conflict"
            if similarity is not None and similarity >= threshold:
                return "near_duplicate"
            return "similar" if similarity is not None and similarity >= 75 else None
        if status == MATCH:
            return "reconciled"
        if status == MISMATCH:
            return "discrepancy"
        return "related" if anchored else None

    def _compare_lines(self, a: InvoiceView, b: InvoiceView, currency_conflict: bool) -> list[FieldResult]:
        if not a.line_items or not b.line_items:
            if a.line_items or b.line_items:
                return [FieldResult("line_items.count", NOT_COMPARABLE, str(len(a.line_items)), str(len(b.line_items)),
                                    explanation="Line items present on one side only")]
            return []
        out: list[FieldResult] = []
        out.append(FieldResult("line_items.count", MATCH if len(a.line_items) == len(b.line_items) else MISMATCH,
                               str(len(a.line_items)), str(len(b.line_items))))
        unmatched = list(b.line_items)
        for li in a.line_items:
            best, best_score = None, 0.0
            for cand in unmatched:
                score = fuzz.token_set_ratio((li.description or "").lower(), (cand.description or "").lower())
                if score > best_score:
                    best, best_score = cand, score
            label = f"line_items[{li.position}]"
            if best is None or best_score < 80:
                out.append(FieldResult(label, MISMATCH, li.description, None, explanation="No matching line on target"))
                continue
            unmatched.remove(best)
            if li.amount is not None and best.amount is not None and not currency_conflict:
                ok = self._money_eq(li.amount, best.amount)
                out.append(FieldResult(f"{label}.amount", MATCH if ok else MISMATCH, _s(li.amount), _s(best.amount),
                                       None if ok else f"{money(best.amount - li.amount):+.2f}", li.description))
            if li.quantity is not None and best.quantity is not None and li.quantity != best.quantity:
                out.append(FieldResult(f"{label}.quantity", MISMATCH, _s(li.quantity), _s(best.quantity),
                                       explanation=li.description))
        for extra in unmatched:
            out.append(FieldResult(f"line_items[target {extra.position}]", MISMATCH, None, extra.description,
                                   explanation="Line only present on target"))
        return out


def text_similarity(a: str, b: str, limit: int = 6000) -> float:
    """Token-set similarity of two documents' text (0-100), bounded for speed."""
    if not a or not b:
        return 0.0
    return float(fuzz.token_set_ratio(a[:limit].lower(), b[:limit].lower()))
