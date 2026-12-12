"""Field-level review status from measurable signals.

Each header field gets one of:

* ``AUTO_ACCEPTED`` - value present, grounded in the source text, not
  ambiguous, extractor confidence at or above the threshold (or, for amounts,
  the total reconciles arithmetically with its components), its page's OCR
  confidence (when OCR was used) at or above ``OCR_MIN_CONFIDENCE``, and no
  validation rule that touches the field failed. A human-verified field is
  always accepted.
* ``NEEDS_REVIEW`` - present but at least one of those signals failed; the
  reasons are listed.
* ``MISSING`` - a required field (or a money field the arithmetic needs) has no
  value.
* ``CONFLICTED`` - two extraction methods (deterministic rules and an LLM in
  hybrid mode) produced different values.

The extractor confidence is a deterministic score from the rules (label
strength, candidate margin), not an LLM's self-reported confidence; LLM
confidences are capped before they get here and never accept a field alone.
"""
from __future__ import annotations

from typing import Any

from app.extraction.schemas import REQUIRED_FIELDS
from app.validation.engine import InvoiceView, Issue

AUTO_ACCEPTED = "AUTO_ACCEPTED"
NEEDS_REVIEW = "NEEDS_REVIEW"
MISSING = "MISSING"
CONFLICTED = "CONFLICTED"

STATUS_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
                 "subtotal", "tax", "discount", "shipping", "total")
# same cut-off as the validation engine's LOW_CONFIDENCE rule; precision of AUTO_ACCEPTED at this
# threshold is measured per dataset by scripts/evaluate.py rather than assumed
CONFIDENCE_THRESHOLD = 0.5
# a total chosen by the trained ranker carries a calibrated P(correct): it alone may auto-accept the
# field only at 0.9 (fixed before the test evaluation; precision there in reports/total_model_evaluation.json)
MODEL_CONFIDENCE_THRESHOLD = 0.9
_ARITHMETIC_FIELDS = ("subtotal", "tax", "discount", "shipping", "total")

# validation rules whose failure casts doubt on more than the field they are reported on
_RULE_FIELDS: dict[str, tuple[str, ...]] = {
    "TOTAL_MISMATCH": ("total", "subtotal", "tax", "discount", "shipping"),
    "SUBTOTAL_MISMATCH": ("subtotal",),
    "LINE_SUM_TOTAL_MISMATCH": ("total",),
    "TAX_MISMATCH": ("tax",),
    "MISSING_CURRENCY": ("currency",),
}
_BLOCKING = {"FAIL", "NEEDS_REVIEW"}


def compute_field_status(view: InvoiceView, issues: list[Issue], quality: dict[str, Any]) -> dict[str, dict[str, Any]]:
    verified = set(quality.get("human_verified_fields") or [])
    conflicts = quality.get("conflicts") or {}
    low_pages = set(quality.get("low_confidence_pages") or [])
    # a total that reconciles with its components corroborates every amount in the equation
    arithmetic_ok = bool(quality.get("total_composition"))
    doubted: dict[str, list[str]] = {}
    for issue in issues:
        if issue.status not in _BLOCKING and issue.severity != "ERROR":
            continue
        for f in _RULE_FIELDS.get(issue.rule_id, (issue.field,) if issue.field else ()):
            doubted.setdefault(f, []).append(issue.rule_id)

    out: dict[str, dict[str, Any]] = {}
    for f in STATUS_FIELDS:
        value = getattr(view, f, None)
        if f in verified and value is not None:
            out[f] = {"status": AUTO_ACCEPTED, "reasons": ["human_verified"]}
            continue
        if f in conflicts:
            out[f] = {"status": CONFLICTED, "reasons": ["methods_disagree"], "alternatives": conflicts[f]}
            continue
        if value is None:
            if f in REQUIRED_FIELDS or f in doubted:
                out[f] = {"status": MISSING, "reasons": ["no_value"]}
            continue
        reasons: list[str] = []
        if f in view.ungrounded_fields:
            reasons.append("not_found_in_source")
        if f in view.ambiguous_fields:
            reasons.append("ambiguous")
        conf = view.field_confidence.get(f)
        corroborated = arithmetic_ok and f in _ARITHMETIC_FIELDS and f not in doubted
        threshold = MODEL_CONFIDENCE_THRESHOLD if (view.field_evidence.get(f) or {}).get("model") else CONFIDENCE_THRESHOLD
        if (conf is None or conf < threshold) and not corroborated:
            reasons.append(f"low_extractor_confidence({conf})")
        page = (view.field_evidence.get(f) or {}).get("page")
        if page is not None and page in low_pages:
            reasons.append(f"low_ocr_confidence_page_{page}")
        reasons.extend(f"rule:{r}" for r in doubted.get(f, []))
        out[f] = {"status": NEEDS_REVIEW if reasons else AUTO_ACCEPTED,
                  "reasons": reasons or ["grounded", "arithmetic_verified" if corroborated else "confident", "rules_pass"]}
    return out


def summarize(statuses: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for s in statuses.values():
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    return counts
