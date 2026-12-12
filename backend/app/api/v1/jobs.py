"""Processing job status and history."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.errors import not_found
from app.db.session import get_db
from app.models import Document, ProcessingHistory, ProcessingJob, User
from app.schemas.api import HistoryOut, JobOut, Page

router = APIRouter(tags=["jobs"])


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> ProcessingJob:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise not_found("Job")
    return job


@router.get("/jobs", response_model=Page[JobOut])
def list_jobs(status: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
              db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> Page[JobOut]:
    stmt = select(ProcessingJob)
    if status:
        stmt = stmt.where(ProcessingJob.status == status.upper())
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ProcessingJob.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return Page(items=[JobOut.model_validate(j) for j in rows], total=total, page=page, page_size=page_size)


@router.get("/history", response_model=Page[HistoryOut])
def processing_history(event: str | None = None, document_id: uuid.UUID | None = None, page: int = Query(1, ge=1),
                       page_size: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                       _: User = Depends(get_current_user)) -> Page[HistoryOut]:
    stmt = select(ProcessingHistory, Document.filename).join(Document, Document.id == ProcessingHistory.document_id)
    if event:
        stmt = stmt.where(ProcessingHistory.event == event)
    if document_id:
        stmt = stmt.where(ProcessingHistory.document_id == document_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(ProcessingHistory.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for h, filename in rows:
        out = HistoryOut.model_validate(h)
        out.filename = filename
        items.append(out)
    return Page(items=items, total=total, page=page, page_size=page_size)
