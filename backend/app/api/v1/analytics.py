"""Dashboard analytics computed live from the database (nothing hard-coded)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Comparison, Document, DocumentStatus, Invoice, ProcessingJob, User, ValidationError

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _percentile(values: list[int], pct: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * pct
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 1)


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> dict[str, Any]:
    live = Document.deleted_at.is_(None)
    by_status = dict(db.execute(select(Document.status, func.count()).where(live).group_by(Document.status)).all())
    total = sum(by_status.values())
    completed = by_status.get(DocumentStatus.COMPLETED.value, 0)
    review = by_status.get(DocumentStatus.NEEDS_REVIEW.value, 0)
    failed = by_status.get(DocumentStatus.FAILED.value, 0)
    processing = sum(by_status.get(s.value, 0) for s in (DocumentStatus.PROCESSING, DocumentStatus.QUEUED, DocumentStatus.PENDING))
    finished = completed + review + failed
    times = [t for (t,) in db.execute(select(Document.processing_ms).where(live, Document.processing_ms.is_not(None))).all()]

    by_type = dict(db.execute(select(Document.file_type, func.count()).where(live).group_by(Document.file_type)).all())
    by_class = dict(db.execute(select(func.coalesce(Document.document_class, "unclassified"), func.count()).where(live)
                               .group_by(Document.document_class)).all())
    validation = dict(db.execute(select(func.coalesce(Invoice.validation_status, "NONE"), func.count())
                                 .join(Document, Document.id == Invoice.document_id).where(live)
                                 .group_by(Invoice.validation_status)).all())
    issues = db.execute(select(ValidationError.rule_id, func.count()).join(Document, Document.id == ValidationError.document_id)
                        .where(live).group_by(ValidationError.rule_id).order_by(func.count().desc()).limit(10)).all()
    issue_total = db.scalar(select(func.count()).select_from(ValidationError).join(Document, Document.id == ValidationError.document_id)
                            .where(live)) or 0
    comps = dict(db.execute(select(Comparison.status, func.count()).group_by(Comparison.status)).all())
    methods = dict(db.execute(select(Invoice.extraction_method, func.count()).group_by(Invoice.extraction_method)).all())
    pages = db.scalar(select(func.coalesce(func.sum(Document.page_count), 0)).where(live)) or 0
    retries = db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.attempt > 1)) or 0

    since = datetime.now(UTC) - timedelta(days=13)
    daily_rows = db.execute(select(Document.created_at, Document.status).where(live, Document.created_at >= since)).all()
    daily: dict[str, dict[str, int]] = {}
    for i in range(14):
        d = (since + timedelta(days=i)).date().isoformat()
        daily[d] = {"uploaded": 0, "completed": 0, "failed": 0}
    for created, status in daily_rows:
        key = created.date().isoformat()
        if key in daily:
            daily[key]["uploaded"] += 1
            if status in (DocumentStatus.COMPLETED.value, DocumentStatus.NEEDS_REVIEW.value):
                daily[key]["completed"] += 1
            elif status == DocumentStatus.FAILED.value:
                daily[key]["failed"] += 1

    s = get_settings()
    return {
        "totals": {
            "documents": total,
            "completed": completed,
            "needs_review": review,
            "failed": failed,
            "processing": processing,
            "pages": int(pages),
            "validation_issues": issue_total,
            "retried_jobs": retries,
        },
        "success_rate": round((completed + review) / finished, 4) if finished else None,
        "processing_time_ms": {"avg": round(sum(times) / len(times), 1) if times else None, "p50": _percentile(times, 0.5),
                               "p95": _percentile(times, 0.95), "samples": len(times)},
        "by_status": by_status,
        "by_file_type": by_type,
        "by_class": by_class,
        "validation_status": validation,
        "top_issues": [{"rule_id": r, "count": c} for r, c in issues],
        "comparisons": comps,
        "extraction_methods": methods,
        "daily": [{"date": d, **v} for d, v in daily.items()],
        "config": {"llm_provider": s.llm_provider, "llm_model": s.openai_model if s.llm_provider.startswith("openai") else None,
                   "embedding_provider": s.embedding_provider, "ocr_engine": s.ocr_primary_engine, "queue_mode": s.queue_mode,
                   "storage_backend": s.storage_backend},
    }
