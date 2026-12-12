"""Audit trail helper for processing_history."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import ProcessingHistory


def record_event(
    session: Session,
    document_id: uuid.UUID,
    event: str,
    *,
    status: str | None = None,
    message: str | None = None,
    details: dict[str, Any] | None = None,
    job_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> ProcessingHistory:
    entry = ProcessingHistory(
        document_id=document_id,
        job_id=job_id,
        user_id=user_id,
        event=event,
        status=status,
        message=(message or "")[:4000] or None,
        details=details,
    )
    session.add(entry)
    return entry
