"""Human corrections and review actions (fully audited).

The invoice's working columns are updated; ``original_extraction`` is never
touched, so the machine output is always recoverable. Each change is written
to ``corrections`` and ``processing_history``. After edits the invoice is
re-validated deterministically.
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.extraction.normalization import (
    invoice_number_key,
    normalize_currency,
    normalize_invoice_number,
    parse_date,
    to_decimal,
)
from app.models import Correction, Document, DocumentStatus, Invoice, LineItem, ReviewStatus, ValidationError
from app.services.field_status import compute_field_status
from app.services.history import record_event
from app.services.reconciliation import invoice_fingerprint
from app.services.views import invoice_view
from app.validation.engine import ValidationEngine

EDITABLE = {"invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", "subtotal", "tax", "tax_rate",
            "discount", "shipping", "other_charges", "total"}
LINE_EDITABLE = {"description", "quantity", "unit_price", "amount", "tax"}


def _s(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return f"{v:.4f}".rstrip("0").rstrip(".")
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def _coerce(field: str, value: Any) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if field == "invoice_date":
        pd = parse_date(value)
        if pd.value is None:
            raise AppError(422, "invalid_value", f"'{value}' is not a valid date", {"field": field})
        return pd.value
    if field == "currency":
        cur = normalize_currency(value)
        if cur is None:
            raise AppError(422, "invalid_value", f"'{value}' is not an ISO 4217 currency code", {"field": field})
        return cur
    if field in ("subtotal", "tax", "tax_rate", "discount", "shipping", "other_charges", "total", "quantity", "unit_price", "amount"):
        dec = to_decimal(value)
        if dec is None:
            raise AppError(422, "invalid_value", f"'{value}' is not a valid number", {"field": field})
        return dec
    if field == "invoice_number":
        return normalize_invoice_number(value)
    return str(value).strip()[:300]


def revalidate(session: Session, inv: Invoice) -> str:
    session.execute(delete(ValidationError).where(ValidationError.invoice_id == inv.id,
                                                  ValidationError.rule_id.notin_(
                                                      ["DUPLICATE_FILE", "DUPLICATE_INVOICE", "CONFLICTING_INVOICE",
                                                       "RECONCILIATION_MISMATCH"])))
    report = ValidationEngine().validate(invoice_view(inv))
    for issue in report.issues:
        session.add(ValidationError(invoice_id=inv.id, document_id=inv.document_id, **issue.as_dict()))
    inv.validation_status = report.status
    inv.requires_review = report.requires_review
    quality = dict(inv.quality or {})
    quality["total_composition"] = report.composition
    quality["field_status"] = compute_field_status(invoice_view(inv), report.issues, quality)
    inv.quality = quality
    return report.status


def apply_corrections(session: Session, doc: Document, inv: Invoice, *, fields: dict[str, Any],
                      line_items: list[dict[str, Any]] | None, action: str | None, reason: str | None,
                      user_id: uuid.UUID | None) -> list[Correction]:
    made: list[Correction] = []
    quality = dict(inv.quality or {})
    verified = set(quality.get("human_verified_fields", []))

    for name, raw_value in fields.items():
        if name not in EDITABLE:
            raise AppError(422, "invalid_field", f"Field '{name}' cannot be corrected", {"field": name})
        new = _coerce(name, raw_value)
        old = getattr(inv, name)
        if _s(old) == _s(new):
            verified.add(name)
            continue
        setattr(inv, name, new)
        verified.add(name)
        made.append(Correction(invoice_id=inv.id, document_id=doc.id, user_id=user_id, action="edit", field_path=name,
                               old_value=_s(old), new_value=_s(new), reason=reason))
        if name == "invoice_number":
            inv.invoice_number_normalized = invoice_number_key(new)

    for li_patch in line_items or []:
        pos = li_patch.get("position")
        delete_flag = bool(li_patch.get("delete"))
        existing = next((li for li in inv.line_items if li.position == pos), None) if pos is not None else None
        if delete_flag:
            if existing is None:
                raise AppError(404, "not_found", f"Line item {pos} not found")
            made.append(Correction(invoice_id=inv.id, document_id=doc.id, user_id=user_id, action="edit",
                                   field_path=f"line_items[{pos}]", old_value=existing.description, new_value=None,
                                   reason=reason or "line deleted"))
            inv.line_items.remove(existing)
            continue
        if existing is None:
            new_pos = max((li.position for li in inv.line_items), default=0) + 1
            existing = LineItem(position=new_pos)
            inv.line_items.append(existing)
            made.append(Correction(invoice_id=inv.id, document_id=doc.id, user_id=user_id, action="edit",
                                   field_path=f"line_items[{new_pos}]", old_value=None, new_value="(added)", reason=reason))
            pos = new_pos
        for key, value in li_patch.items():
            if key in ("position", "delete"):
                continue
            if key not in LINE_EDITABLE:
                raise AppError(422, "invalid_field", f"Line item field '{key}' cannot be corrected")
            new = _coerce(key, value) if key != "description" else (str(value).strip() if value else None)
            old = getattr(existing, key)
            if _s(old) == _s(new):
                continue
            setattr(existing, key, new)
            made.append(Correction(invoice_id=inv.id, document_id=doc.id, user_id=user_id, action="edit",
                                   field_path=f"line_items[{pos}].{key}", old_value=_s(old), new_value=_s(new), reason=reason))

    if made:
        inv.is_corrected = True
        inv.fingerprint = invoice_fingerprint(inv)
    quality["human_verified_fields"] = sorted(verified)
    inv.quality = quality
    session.flush()
    status = revalidate(session, inv)

    if action:
        if action not in ("approve", "reject", "flag"):
            raise AppError(422, "invalid_action", "action must be approve, reject or flag")
        inv.review_status = {"approve": ReviewStatus.APPROVED, "reject": ReviewStatus.REJECTED,
                             "flag": ReviewStatus.FLAGGED}[action].value
        made.append(Correction(invoice_id=inv.id, document_id=doc.id, user_id=user_id, action=action, reason=reason))
        if action == "approve":
            inv.requires_review = False

    for c in made:
        session.add(c)

    # document-level status follows its records
    reviews = [i.review_status for i in doc.invoices]
    if reviews and all(r == ReviewStatus.APPROVED.value for r in reviews):
        doc.review_status = ReviewStatus.APPROVED.value
        doc.status = DocumentStatus.COMPLETED.value
    elif any(r == ReviewStatus.REJECTED.value for r in reviews):
        doc.review_status = ReviewStatus.REJECTED.value
        doc.status = DocumentStatus.NEEDS_REVIEW.value
    elif any(r == ReviewStatus.FLAGGED.value for r in reviews) or any(i.requires_review for i in doc.invoices):
        doc.review_status = ReviewStatus.FLAGGED.value if any(r == ReviewStatus.FLAGGED.value for r in reviews) else doc.review_status
        doc.status = DocumentStatus.NEEDS_REVIEW.value
    else:
        doc.status = DocumentStatus.COMPLETED.value

    record_event(session, doc.id, "corrected" if any(c.action == "edit" for c in made) else f"review_{action or 'noop'}",
                 status=doc.status, user_id=user_id,
                 details={"changes": [{"field": c.field_path, "old": c.old_value, "new": c.new_value, "action": c.action}
                                      for c in made], "validation_status": status})
    return made
