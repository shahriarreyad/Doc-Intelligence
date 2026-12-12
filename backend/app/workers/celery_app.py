"""Celery application. Start a worker with:

    celery -A app.workers.celery_app worker --loglevel=INFO --concurrency=2
(on Windows add ``--pool=solo`` or ``--pool=threads``)
"""
from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging()

celery_app = Celery("documind", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_acks_late=True,  # re-deliver if a worker dies mid-task
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # fair scheduling for long OCR jobs
    task_time_limit=settings.celery_task_time_limit,
    task_soft_time_limit=settings.celery_task_soft_time_limit,
    worker_concurrency=settings.worker_concurrency,
    result_expires=60 * 60 * 24,
    broker_connection_retry_on_startup=True,
    task_routes={"app.workers.tasks.process_document_task": {"queue": "documents"}},
    task_default_queue="documents",
)
app = celery_app
