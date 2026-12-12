"""Cross-document verification endpoints."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_reviewer
from app.api.v1.documents import comparison_out, get_document
from app.core.errors import AppError, not_found
from app.db.session import get_db
from app.models import Comparison, Correction, Invoice, ReviewStatus, User
from app.schemas.api import CompareRequest, ComparisonOut, ComparisonReviewRequest, Page
from app.services.history import record_event
from app.services.reconciliation import compare_invoices

router = APIRouter(prefix="/verification", tags=["verification"])


def _pick_invoice(db: Session, document_id: uuid.UUID, invoice_id: uuid.UUID | None, other: Invoice | None = None) -> Invoice:
    if invoice_id:
        inv = db.get(Invoice, invoice_id)
        if inv is None or inv.document_id != document_id:
            raise not_found("Invoice")
        return inv
    invoices = list(db.scalars(select(Invoice).where(Invoice.document_id == document_id).order_by(Invoice.record_index)
                               .options(selectinload(Invoice.line_items))))
    if not invoices:
        raise AppError(409, "no_extraction", "Document has no extracted records yet; wait for processing to finish")
    if other is not None and other.invoice_number_normalized:
        # ledger with many rows: pick the row with the same invoice number
        for inv in invoices:
            if inv.invoice_number_normalized == other.invoice_number_normalized:
                return inv
    return invoices[0]


@router.post("/compare", response_model=ComparisonOut, status_code=201)
def compare(body: CompareRequest, db: Session = Depends(get_db), user: User = Depends(require_reviewer)) -> ComparisonOut:
    """Compare two documents field by field (PDF-PDF, PDF-Excel, invoice-receipt are detected automatically)."""
    if body.source_document_id == body.target_document_id and body.source_invoice_id == body.target_invoice_id:
        raise AppError(422, "same_document", "Choose two different documents or records")
    src_doc = get_document(db, body.source_document_id)
    tgt_doc = get_document(db, body.target_document_id)
    src = _pick_invoice(db, src_doc.id, body.source_invoice_id)
    tgt = _pick_invoice(db, tgt_doc.id, body.target_invoice_id, other=src)
    if body.source_invoice_id is None and body.target_invoice_id is not None:
        src = _pick_invoice(db, src_doc.id, None, other=tgt)
    comp = compare_invoices(db, src, tgt, triggered_by="user", user_id=user.id)
    record_event(db, src_doc.id, "compared", user_id=user.id, status=comp.status,
                 details={"target_document_id": str(tgt_doc.id), "comparison_type": comp.comparison_type})
    db.commit()
    db.refresh(comp)
    return comparison_out(comp, db)


@router.get("/{comparison_id}", response_model=ComparisonOut)
def get_comparison(comparison_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> ComparisonOut:
    comp = db.get(Comparison, comparison_id)
    if comp is None:
        raise not_found("Comparison")
    return comparison_out(comp, db)


@router.get("", response_model=Page[ComparisonOut])
def list_comparisons(status: str | None = None, comparison_type: str | None = None, relationship: str | None = None,
                     requires_review: bool | None = None, page: int = Query(1, ge=1),
                     page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db),
                     _: User = Depends(get_current_user)) -> Page[ComparisonOut]:
    stmt = select(Comparison)
    if status:
        stmt = stmt.where(Comparison.status == status.upper())
    if comparison_type:
        stmt = stmt.where(Comparison.comparison_type == comparison_type)
    if relationship:
        stmt = stmt.where(Comparison.relationship_type == relationship)
    if requires_review is not None:
        stmt = stmt.where(Comparison.requires_review == requires_review)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.options(selectinload(Comparison.results)).order_by(Comparison.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size))
    return Page(items=[comparison_out(c, db) for c in rows], total=total, page=page, page_size=page_size)


@router.post("/{comparison_id}/review", response_model=ComparisonOut)
def review_comparison(comparison_id: uuid.UUID, body: ComparisonReviewRequest, db: Session = Depends(get_db),
                      user: User = Depends(require_reviewer)) -> ComparisonOut:
    comp = db.get(Comparison, comparison_id)
    if comp is None:
        raise not_found("Comparison")
    comp.review_status = {"approve": ReviewStatus.APPROVED, "reject": ReviewStatus.REJECTED,
                          "flag": ReviewStatus.FLAGGED}[body.action].value
    if body.action == "approve":
        comp.requires_review = False
    if comp.target_invoice_id:
        db.add(Correction(invoice_id=comp.target_invoice_id, document_id=comp.target_document_id, user_id=user.id,
                          action=body.action, field_path=f"comparison:{comp.id}", reason=body.reason))
    record_event(db, comp.target_document_id, f"comparison_{body.action}", user_id=user.id,
                 details={"comparison_id": str(comp.id), "reason": body.reason})
    db.commit()
    return comparison_out(comp, db)
