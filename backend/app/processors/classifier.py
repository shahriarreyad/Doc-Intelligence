"""Deterministic document-type classifier with recorded evidence.

Classes: ``invoice``, ``receipt``, ``statement``, ``ledger`` (multi-record
spreadsheet) and ``unknown``. Every class is scored from weighted, named
features; the decision and the features that fired are returned so the UI and
the audit trail can show *why* a document was routed to a given extractor.

Features are intentionally simple and inspectable. "Tax invoice" / "invoice
no" are only weak invoice evidence: simplified tax invoices printed by tills
(common in the SROIE receipts) are receipts. Strong invoice evidence is
billing structure (bill to, due date, payment terms); strong receipt evidence
is till vocabulary (cashier, cash, change, rounding, table, thank you).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.processors.base import ProcessedDocument

FEATURES: dict[str, list[tuple[str, re.Pattern[str], float]]] = {
    "invoice": [
        ("bill_to", re.compile(r"\b(bill(ed)?\s*to|invoice\s*to|sold\s*to|ship\s*to)\b", re.I), 2.5),
        ("due_date", re.compile(r"\b(due\s*date|payment\s*due|pay\s*by)\b", re.I), 2.5),
        ("payment_terms", re.compile(r"\b(payment\s*terms|terms\s*:|net\s*\d{1,3}\b|bank\s*details|iban|swift|remit)", re.I), 2.0),
        ("invoice_date_label", re.compile(r"\binvoice\s*date\b|date\s*of\s*issue|issue\s*date", re.I), 2.0),
        ("purchase_order", re.compile(r"\b(p\.?o\.?\s*(no|number|#)|purchase\s*order)\b", re.I), 1.5),
        ("invoice_word", re.compile(r"\binvoice\b", re.I), 1.0),
        ("invoice_number_label", re.compile(r"\binvoice\s*(no|number|#)", re.I), 0.5),
    ],
    "receipt": [
        ("receipt_word", re.compile(r"\breceipt\b|\bstruk\b|\bnota\b", re.I), 2.0),
        ("cashier", re.compile(r"\b(cashier|kasir|operator|served\s*by|server)\b", re.I), 2.0),
        ("cash_change", re.compile(r"\b(change|kemb?al[il]\w*|kenbal\w*|tunai|cash)\b", re.I), 2.0),
        ("thank_you", re.compile(r"thank\s*you|terima\s*kasih|please\s*come\s*again|see\s*you", re.I), 1.5),
        ("rounding", re.compile(r"round(ing)?\s*(adj|adjustment)?|rounded", re.I), 1.0),
        ("simplified_tax_invoice", re.compile(r"simplified\s*tax\s*invoice|cash\s*(sales|bill)", re.I), 2.0),
        ("table_pos", re.compile(r"\b(table|tbl|pax|guest|pos\b|terminal|counter|order\s*#?\d)", re.I), 1.0),
        ("card_payment", re.compile(r"\b(visa|master\s*card|mastercard|debit|credit\s*card|e-?wallet|gopay|ovo|qris|shopeepay|dana)\b|^\W*(card|kartu)\b", re.I | re.M), 1.0),
        ("item_count", re.compile(r"\b(qty|items?)\s*[:x]?\s*\d+|\btotal\s*(qty|items?)\b", re.I), 0.8),
    ],
    "statement": [
        ("statement_word", re.compile(r"\bstatement\b|\btransaction\s*(annex|history|list)", re.I), 2.5),
        ("balances", re.compile(r"\b(opening|closing|previous|brought\s*forward)\s*balance\b", re.I), 2.5),
        ("account_number", re.compile(r"\baccount\s*(no|number)\b", re.I), 1.0),
    ],
}
THRESHOLD = 1.5
# a line that *starts* with a total label and carries an amount (not prose such as "report a total of ...")
# (up to 12 characters of photo-edge noise may precede the label)
TOTAL_LINE = re.compile(r"^.{0,12}?\b(grand\s*)?(sub\s*)?tota[l1\]]\W{0,4}(rp\.?|rm|\$)?\s*\d", re.I | re.M)
INVOICE_STRUCTURE = ("bill_to", "due_date", "payment_terms", "invoice_date_label", "purchase_order", "invoice_word")


@dataclass
class Classification:
    label: str
    confidence: float
    scores: dict[str, float]
    evidence: dict[str, list[str]] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"label": self.label, "confidence": self.confidence, "scores": self.scores, "evidence": self.evidence}


def _ledger(processed: ProcessedDocument) -> bool:
    if not processed.sheets:
        return False
    rows = sum(len(s.rows) for s in processed.sheets)
    has_invoice_col = any(any("invoice" in h.lower() for h in s.header) for s in processed.sheets)
    return has_invoice_col and rows > 1 and not any(s.key_values for s in processed.sheets)


def classify(processed: ProcessedDocument) -> Classification:
    if _ledger(processed):
        return Classification("ledger", 0.9, {"ledger": 1.0}, {"ledger": ["multi-row sheet with an invoice column"]})
    head = " ".join(p.text for p in processed.pages[:3])[:12000]
    # a disclaimer such as "not a real invoice" is not evidence of an invoice
    head = re.sub(r"\bnot\s+(?:a|an)\s+(?:real\s+|valid\s+)?(?:invoice|receipt)\b", " ", head, flags=re.I)
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}
    for label, feats in FEATURES.items():
        total = 0.0
        for name, pattern, weight in feats:
            if pattern.search(head):
                total += weight
                evidence.setdefault(label, []).append(name)
        scores[label] = round(total, 2)
    # a total block with no billing structure at all is what a till receipt looks like
    if TOTAL_LINE.search(head) and not set(evidence.get("invoice", [])) & set(INVOICE_STRUCTURE):
        scores["receipt"] = round(scores["receipt"] + 1.5, 2)
        evidence.setdefault("receipt", []).append("total_block_without_billing_structure")
    # page count is weak evidence for statements; receipts are short
    if processed.page_count >= 20:
        scores["statement"] = round(scores["statement"] + 1.5, 2)
        evidence.setdefault("statement", []).append(f"{processed.page_count}_pages")
    if processed.sheets and scores["invoice"] < THRESHOLD:
        return Classification("invoice", 0.5, scores, evidence | {"invoice": ["spreadsheet_form"]})
    label = max(scores, key=lambda k: scores[k])
    ranked = sorted(scores.values(), reverse=True)
    if ranked[0] < THRESHOLD:
        return Classification("unknown", 0.3, scores, evidence)
    margin = ranked[0] - ranked[1]
    confidence = round(min(0.95, 0.5 + 0.1 * margin + 0.05 * ranked[0]), 2)
    return Classification(label, confidence, scores, evidence)
