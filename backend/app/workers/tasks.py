"""Celery tasks. Each document is an independent task (error isolation)."""
from __future__ import annotations

import logging

from celery.exceptions import SoftTimeLimitExceeded

from app.services.pipeline import TransientPipelineError, mark_job_failed, run_job
from app.workers.celery_app import celery_app

log = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="app.workers.tasks.process_document_task",
    autoretry_for=(TransientPipelineError,),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def process_document_task(self, job_id: str) -> str:  # noqa: ANN001
    try:
        return run_job(job_id)
    except SoftTimeLimitExceeded:
        mark_job_failed(job_id, "Processing exceeded the time limit; retry to resume from the last checkpoint")
        return "FAILED"
    except TransientPipelineError as exc:
        if self.request.retries >= self.max_retries:
            mark_job_failed(job_id, f"Transient error persisted after {self.max_retries} retries: {exc}")
            return "FAILED"
        log.info("transient failure for job %s (retry %s): %s", job_id, self.request.retries + 1, exc)
        raise
