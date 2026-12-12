"""Celery task retry behaviour and job idempotency."""
from __future__ import annotations

import pytest

from app.services import pipeline
from app.services.pipeline import TransientPipelineError
from app.workers import tasks
from app.workers.celery_app import celery_app


@pytest.fixture()
def eager():
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = False
    yield
    celery_app.conf.task_always_eager = False


def test_task_retries_transient_errors_then_succeeds(eager, monkeypatch):
    calls = {"n": 0}

    def flaky(job_id):
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransientPipelineError("storage timeout")
        return "COMPLETED"

    monkeypatch.setattr(tasks, "run_job", flaky)
    result = tasks.process_document_task.apply(args=["00000000-0000-0000-0000-000000000001"])
    assert result.get() == "COMPLETED"
    assert calls["n"] == 3


def test_task_marks_failed_after_max_retries(eager, monkeypatch):
    failed = {}
    monkeypatch.setattr(tasks, "run_job", lambda job_id: (_ for _ in ()).throw(TransientPipelineError("down")))
    monkeypatch.setattr(tasks, "mark_job_failed", lambda job_id, msg: failed.update(job=job_id, msg=msg))
    result = tasks.process_document_task.apply(args=["job-x"])
    assert result.get() == "FAILED"
    assert failed["job"] == "job-x" and "persisted" in failed["msg"]


def test_task_configuration_is_production_safe():
    conf = celery_app.conf
    assert conf.task_acks_late and conf.task_reject_on_worker_lost and conf.worker_prefetch_multiplier == 1
    assert tasks.process_document_task.max_retries == 3


def test_run_job_is_idempotent_for_completed_jobs(clean_db):
    import uuid

    from app.db.session import session_scope
    from app.models import Document, ProcessingJob

    with session_scope() as s:
        d = Document(filename="x.pdf", storage_key=f"k/{uuid.uuid4()}", content_type="application/pdf", file_type="pdf",
                     size_bytes=1, sha256="0" * 64)
        s.add(d)
        s.flush()
        j = ProcessingJob(document_id=d.id, status="COMPLETED")
        s.add(j)
        s.flush()
        jid = j.id
    assert pipeline.run_job(jid) == "COMPLETED"  # duplicate delivery does not reprocess
    assert pipeline.run_job(uuid.uuid4()) == "MISSING"
