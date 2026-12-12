"""Manual review queue and validation centre listings."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import Correction, Document, Invoice, ReviewStatus, User, ValidationError
from app.schemas.api import CorrectionOut, Page

router = APIRouter(tags=["review"])


@router.get("/review/queue")
def review_queue(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                 include_resolved: bool = False, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)) -> dict[str, Any]:
    stmt = (select(Invoice, Document).join(Document, Document.id == Invoice.document_id).where(Document.deleted_at.is_(None)))
    if not include_resolved:
        stmt = stmt.where(Invoice.requires_review.is_(True), Invoice.review_status != ReviewStatus.APPROVED.value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.options(selectinload(Invoice.validation_errors)).order_by(Document.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for inv, doc in rows:
        items.append({
            "invoice_id": str(inv.id), "document_id": str(doc.id), "filename": doc.filename, "file_type": doc.file_type,
            "document_status": doc.status, "invoice_number": inv.invoice_number, "supplier_name": inv.supplier_name,
            "total": f"{inv.total:.2f}" if inv.total is not None else None, "currency": inv.currency,
            "validation_status": inv.validation_status, "review_status": inv.review_status,
            "issues": [{"rule_id": e.rule_id, "status": e.status, "field": e.field, "explanation": e.explanation}
                       for e in inv.validation_errors][:8],
            "confidence": inv.confidence, "extraction_method": inv.extraction_method, "created_at": doc.created_at.isoformat(),
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/validation/issues")
def validation_issues(rule_id: str | None = None, status: str | None = None, page: int = Query(1, ge=1),
                      page_size: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                      _: User = Depends(get_current_user)) -> dict[str, Any]:
    stmt = (select(ValidationError, Document.filename, Invoice.invoice_number)
            .join(Document, Document.id == ValidationError.document_id)
            .join(Invoice, Invoice.id == ValidationError.invoice_id)
            .where(Document.deleted_at.is_(None)))
    if rule_id:
        stmt = stmt.where(ValidationError.rule_id == rule_id)
    if status:
        stmt = stmt.where(ValidationError.status == status.upper())
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(ValidationError.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    rules = db.execute(select(ValidationError.rule_id, ValidationError.status, func.count())
                       .join(Document, Document.id == ValidationError.document_id).where(Document.deleted_at.is_(None))
                       .group_by(ValidationError.rule_id, ValidationError.status)).all()
    return {
        "total": total, "page": page, "page_size": page_size,
        "rules": [{"rule_id": r, "status": s, "count": c} for r, s, c in rules],
        "items": [{"id": str(e.id), "document_id": str(e.document_id), "invoice_id": str(e.invoice_id), "filename": fn,
                   "invoice_number": num, "rule_id": e.rule_id, "severity": e.severity, "status": e.status, "field": e.field,
                   "expected": e.expected, "actual": e.actual, "difference": e.difference, "evidence": e.evidence,
                   "explanation": e.explanation, "created_at": e.created_at.isoformat()} for e, fn, num in rows],
    }


@router.get("/corrections", response_model=Page[CorrectionOut])
def corrections(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                _: User = Depends(get_current_user)) -> Page[CorrectionOut]:
    total = db.scalar(select(func.count()).select_from(Correction)) or 0
    rows = db.scalars(select(Correction).order_by(Correction.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return Page(items=[CorrectionOut.model_validate(c) for c in rows], total=total, page=page, page_size=page_size)
