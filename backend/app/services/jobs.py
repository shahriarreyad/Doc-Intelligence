"""Job creation and dispatch.

QUEUE_MODE
  celery - publish to Redis; a separate worker process runs the job (production)
  local  - bounded in-process thread pool (development without Redis)
  inline - run synchronously in the caller (tests)
"""
from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, DocumentStatus, JobStatus, ProcessingJob
from app.services.history import record_event

log = logging.getLogger(__name__)
_executor: ThreadPoolExecutor | None = None
_lock = threading.Lock()


def _local_executor() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=get_settings().worker_concurrency, thread_name_prefix="documind-job")
        return _executor


def create_job(session: Session, doc: Document, job_type: str = "process", user_id: uuid.UUID | None = None,
               resume: bool = False) -> ProcessingJob:
    previous = session.scalar(select(func.max(ProcessingJob.attempt)).where(ProcessingJob.document_id == doc.id)) or 0
    last = session.scalars(select(ProcessingJob).where(ProcessingJob.document_id == doc.id)
                           .order_by(ProcessingJob.created_at.desc()).limit(1)).first()
    job = ProcessingJob(document_id=doc.id, job_type=job_type, status=JobStatus.QUEUED.value, attempt=previous + 1,
                        checkpoint=(last.checkpoint if (resume and last and last.checkpoint) else {}))
    session.add(job)
    doc.status = DocumentStatus.QUEUED.value
    session.flush()
    record_event(session, doc.id, "queued", status="QUEUED", job_id=job.id, user_id=user_id,
                 details={"job_type": job_type, "attempt": job.attempt, "resume": resume})
    return job


def dispatch(job_ids: list[uuid.UUID]) -> None:
    """Send jobs for execution. Call only after the creating transaction has committed."""
    mode = get_settings().queue_mode
    for jid in job_ids:
        if mode == "celery":
            from app.services.pipeline import run_job  # noqa: F401  (ensures import errors surface early)
            from app.workers.tasks import process_document_task

            result = process_document_task.apply_async(args=[str(jid)], task_id=str(jid))
            log.info("enqueued job %s as celery task %s", jid, result.id)
        elif mode == "local":
            from app.services.pipeline import run_job

            _local_executor().submit(_safe_run, run_job, jid)
        else:
            from app.services.pipeline import TransientPipelineError, mark_job_failed, run_job

            try:
                run_job(jid)
            except TransientPipelineError as exc:
                mark_job_failed(jid, str(exc))


def _safe_run(fn, jid: uuid.UUID) -> None:  # noqa: ANN001
    from app.services.pipeline import TransientPipelineError, mark_job_failed

    try:
        fn(jid)
    except TransientPipelineError as exc:
        mark_job_failed(jid, str(exc))
    except Exception:  # never let a thread die silently
        log.exception("local job %s crashed", jid)
