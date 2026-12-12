"""End-to-end processing of one document (runs inside a worker, never in a request).

Stages and progress:
  load (0-5) -> text extraction / OCR (5-70, per page, checkpointed)
  -> AI extraction (70-82) -> validation (82-88) -> reconciliation (88-94)
  -> embeddings (94-100)

Large PDFs: pages are streamed one at a time and committed in batches of
``PDF_PAGE_BATCH_SIZE``. The job checkpoint records the last committed page,
so a retried job resumes instead of starting over.
"""
from __future__ import annotations

import logging
import time
import traceback
import uuid
from datetime import UTC, datetime

import psutil
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import session_scope
from app.extraction.invoice_extractor import InvoiceExtractor
from app.extraction.normalization import invoice_number_key
from app.extraction.schemas import ExtractionOutcome
from app.models import (
    Document,
    DocumentEmbedding,
    DocumentStatus,
    ExtractedText,
    Invoice,
    JobStatus,
    LineItem,
    ProcessingJob,
    ValidationError,
)
from app.processors.base import PageResult, ProcessedDocument, ProcessingError
from app.processors.classifier import classify
from app.processors.document_router import process_document
from app.processors.pdf_processor import extract_tables, iter_pdf_pages, open_pdf
from app.search.embeddings import chunk_pages, get_embedding_provider
from app.services.field_status import compute_field_status
from app.services.history import record_event
from app.services.reconciliation import invoice_fingerprint, reconcile_document
from app.services.views import invoice_view
from app.storage import StorageError, get_storage
from app.validation.engine import ValidationEngine

log = logging.getLogger(__name__)


class TransientPipelineError(RuntimeError):
    """Retryable failure (storage/network). The job may be retried automatically."""


def _now() -> datetime:
    return datetime.now(UTC)


def _rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


class Pipeline:
    def __init__(self, session: Session, job: ProcessingJob, doc: Document):
        self.session = session
        self.job = job
        self.doc = doc
        self.settings = get_settings()
        self._low_confidence_pages: list[int] = []
        self.peak_mb = _rss_mb()

    # ------------------------------------------------------------------ helpers
    def progress(self, value: float, stage: str, commit: bool = True) -> None:
        self.job.progress = round(min(100.0, value), 1)
        self.job.stage = stage
        self.peak_mb = max(self.peak_mb, _rss_mb())
        self.job.peak_memory_mb = round(self.peak_mb, 1)
        if commit:
            self.session.commit()

    def _store_page(self, page: PageResult) -> None:
        self.session.add(ExtractedText(
            document_id=self.doc.id, page_number=page.page_number, sheet_name=page.sheet_name, source=page.source,
            text=page.text or "", char_count=page.char_count, ocr_confidence=page.ocr_confidence, error=page.error,
            extra={**page.metadata, **({"tables": page.tables[:5]} if page.tables else {})},
        ))

    # ------------------------------------------------------------------ text stage
    def extract_text(self, data: bytes) -> ProcessedDocument:
        if self.doc.file_type == "pdf":
            return self._extract_pdf(data)
        processed = process_document(data, self.doc.file_type)
        self.session.execute(delete(ExtractedText).where(ExtractedText.document_id == self.doc.id))
        for page in processed.pages:
            self._store_page(page)
        self.job.pages_total = processed.page_count
        self.job.pages_done = processed.page_count
        self.progress(70, "text_extracted")
        return processed

    def _extract_pdf(self, data: bytes) -> ProcessedDocument:
        s = self.settings
        pdf = open_pdf(data)
        total = min(pdf.page_count, s.max_pages_per_document)
        pdf.close()
        self.job.pages_total = total
        self.doc.page_count = total

        resume_from = int((self.job.checkpoint or {}).get("last_page", 0))
        existing = set(self.session.scalars(select(ExtractedText.page_number).where(ExtractedText.document_id == self.doc.id)))
        if resume_from and existing and max(existing) >= resume_from:
            self.session.execute(delete(ExtractedText).where(ExtractedText.document_id == self.doc.id,
                                                             ExtractedText.page_number > resume_from))
            record_event(self.session, self.doc.id, "resumed", job_id=self.job.id,
                         message=f"Resuming after page {resume_from} from checkpoint")
        else:
            resume_from = 0
            self.session.execute(delete(ExtractedText).where(ExtractedText.document_id == self.doc.id))
        self.session.commit()

        tables = extract_tables(data, s.pdf_table_extraction_max_pages) if resume_from == 0 else {}
        batch = 0
        for page, _ in iter_pdf_pages(data, start_page=resume_from + 1, tables=tables):
            self._store_page(page)
            batch += 1
            self.job.pages_done = page.page_number
            if batch >= s.pdf_page_batch_size or page.page_number == total:
                self.job.checkpoint = {"last_page": page.page_number}
                self.progress(5 + 65 * page.page_number / max(total, 1), f"text_page_{page.page_number}_of_{total}")
                batch = 0
        self.session.commit()

        texts = list(self.session.scalars(
            select(ExtractedText).where(ExtractedText.document_id == self.doc.id).order_by(ExtractedText.page_number)))
        pages = [PageResult(t.page_number, t.text, t.source, t.ocr_confidence, error=t.error) for t in texts]
        ocr_pages = sum(1 for p in pages if p.source.startswith("ocr"))
        failed = [p.page_number for p in pages if p.error]
        warnings = [f"{len(failed)} page(s) had errors: {failed[:20]}"] if failed else []
        return ProcessedDocument("pdf", total, pages, is_scanned=ocr_pages >= max(1, len(pages) / 2), warnings=warnings,
                                 metadata={"ocr_pages": ocr_pages})

    # ------------------------------------------------------------------ persistence
    def save_extraction(self, outcome: ExtractionOutcome) -> list[Invoice]:
        self.session.execute(delete(Invoice).where(Invoice.document_id == self.doc.id))
        self.session.flush()
        saved: list[Invoice] = []
        for norm, raw in zip(outcome.invoices, outcome.raw or [{}] * len(outcome.invoices), strict=False):
            inv = Invoice(
                document_id=self.doc.id,
                record_index=norm.record_index,
                document_class=self.doc.document_class if norm.document_type in ("other", None) else norm.document_type,
                invoice_number=norm.invoice_number,
                invoice_number_normalized=invoice_number_key(norm.invoice_number),
                invoice_date=norm.invoice_date,
                supplier_name=norm.supplier_name,
                customer_name=norm.customer_name,
                currency=norm.currency,
                subtotal=norm.subtotal, tax=norm.tax, tax_rate=norm.tax_rate, discount=norm.discount,
                shipping=norm.shipping, other_charges=norm.other_charges, total=norm.total,
                extraction_method=outcome.method,
                model_name=outcome.model_name,
                prompt_version=outcome.prompt_version,
                extraction_version=outcome.extraction_version,
                field_evidence=norm.field_evidence,
                field_confidence=norm.field_confidence,
                missing_fields=norm.missing_fields,
                original_extraction={"raw": raw, "normalized": norm.model_dump(mode="json")},
                quality={"ungrounded_fields": norm.ungrounded_fields, "ambiguous_fields": norm.ambiguous_fields,
                         "human_verified_fields": [], "warnings": norm.warnings, "conflicts": norm.conflicts,
                         "low_confidence_pages": self._low_confidence_pages},
                llm_usage=outcome.usage,
            )
            if inv.document_class == "ledger":
                inv.document_class = "invoice"
            confs = [v for v in norm.field_confidence.values() if v is not None]
            inv.confidence = round(sum(confs) / len(confs), 3) if confs else None
            for li in norm.line_items:
                inv.line_items.append(LineItem(position=li.position, description=li.description, quantity=li.quantity,
                                               unit_price=li.unit_price, amount=li.amount, tax=li.tax,
                                               source_page=li.source_page, evidence=li.evidence))
            inv.fingerprint = invoice_fingerprint(inv)
            self.session.add(inv)
            saved.append(inv)
        self.session.flush()
        return saved

    def validate(self, invoices: list[Invoice]) -> None:
        engine = ValidationEngine()
        for inv in invoices:
            self.session.execute(delete(ValidationError).where(ValidationError.invoice_id == inv.id))
            report = engine.validate(invoice_view(inv))
            for issue in report.issues:
                self.session.add(ValidationError(invoice_id=inv.id, document_id=self.doc.id, **issue.as_dict()))
            inv.validation_status = report.status
            inv.requires_review = report.requires_review
            q = dict(inv.quality or {})
            q["total_composition"] = report.composition
            q["checks_run"] = report.checks_run
            q["field_status"] = compute_field_status(invoice_view(inv), report.issues, q)
            inv.quality = q

    def embed(self, processed: ProcessedDocument, invoices: list[Invoice]) -> int:
        provider = get_embedding_provider()
        self.session.execute(delete(DocumentEmbedding).where(DocumentEmbedding.document_id == self.doc.id))
        if provider is None:
            return 0
        header_parts = [f"Document: {self.doc.filename}", f"Type: {self.doc.document_class}"]
        for inv in invoices[:5]:
            header_parts.append(
                f"Invoice {inv.invoice_number or '?'} dated {inv.invoice_date or '?'} from {inv.supplier_name or '?'} "
                f"to {inv.customer_name or '?'} total {inv.total or '?'} {inv.currency or ''}. Items: "
                + "; ".join((li.description or "") for li in inv.line_items[:15])
            )
        chunks = chunk_pages([(p.page_number, p.text) for p in processed.pages], header="\n".join(header_parts))
        if not chunks:
            return 0
        vectors = provider.embed([c.content for c in chunks])
        for chunk, vec in zip(chunks, vectors, strict=False):
            self.session.add(DocumentEmbedding(document_id=self.doc.id, chunk_index=chunk.index,
                                               page_number=chunk.page_number, content=chunk.content[:4000],
                                               embedding=vec, embedding_model=provider.model))
        return len(chunks)

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        start = time.perf_counter()
        doc, job = self.doc, self.job
        doc.status = DocumentStatus.PROCESSING.value
        doc.processing_started_at = _now()
        doc.error_message = None
        job.status = JobStatus.PROCESSING.value
        job.started_at = job.started_at or _now()
        job.error = None
        record_event(self.session, doc.id, "processing_started", status="PROCESSING", job_id=job.id,
                     details={"attempt": job.attempt})
        self.progress(2, "loading")

        try:
            data = get_storage().get(doc.storage_key)
        except StorageError as exc:
            raise TransientPipelineError(str(exc)) from exc
        self.progress(5, "loaded")

        processed = self.extract_text(data)
        del data
        doc.page_count = processed.page_count
        doc.is_scanned = processed.is_scanned
        classification = classify(processed)
        doc.document_class = classification.label
        extra = dict(doc.extra or {})
        extra["classification"] = classification.as_dict()
        extra.update({"warnings": processed.warnings, **{k: v for k, v in processed.metadata.items() if k != "pdf_metadata"}})
        if processed.sheets:
            extra["sheets"] = [{"name": s.name, "rows": len(s.rows), "hidden": s.hidden, "formula_cells": len(s.formulas)}
                               for s in processed.sheets]

        self.progress(72, "ai_extraction")
        threshold = self.settings.ocr_min_confidence
        self._low_confidence_pages = [p.page_number for p in processed.pages
                                      if p.source.startswith("ocr") and p.ocr_confidence is not None
                                      and p.ocr_confidence < threshold][:200]
        outcome = InvoiceExtractor().extract(processed, classification)
        doc.processing_mode = outcome.method + (f" ({outcome.model_name})" if outcome.model_name else "")
        doc.extraction_version = outcome.extraction_version
        extra["extraction_warnings"] = outcome.warnings
        extra["pages_used_for_extraction"] = outcome.pages_used[:50]
        doc.extra = extra
        invoices = self.save_extraction(outcome)
        record_event(self.session, doc.id, "extracted", job_id=job.id, message=f"{len(invoices)} record(s) via {outcome.method}",
                     details={"usage": outcome.usage, "warnings": outcome.warnings})

        self.progress(84, "validation")
        self.validate(invoices)
        self.session.flush()

        self.progress(90, "reconciliation")
        stats = reconcile_document(self.session, doc)
        self.session.flush()

        self.progress(95, "embeddings")
        try:
            n_chunks = self.embed(processed, invoices)
        except Exception as exc:  # embeddings are non-critical: keyword search still works
            log.warning("embedding failed for %s: %s", doc.id, exc)
            n_chunks = 0
            record_event(self.session, doc.id, "embedding_failed", job_id=job.id, message=str(exc)[:500])

        needs_review = any(i.requires_review for i in invoices) or not invoices
        all_pages_failed = processed.pages and all(p.error for p in processed.pages)
        if all_pages_failed and not any(p.text for p in processed.pages):
            raise ProcessingError("No text could be extracted from any page: " + (processed.pages[0].error or ""))
        doc.status = DocumentStatus.NEEDS_REVIEW.value if needs_review else DocumentStatus.COMPLETED.value
        doc.processing_completed_at = _now()
        doc.processing_ms = int((time.perf_counter() - start) * 1000)
        job.status = JobStatus.COMPLETED.value
        job.finished_at = _now()
        self.progress(100, "done", commit=False)
        record_event(self.session, doc.id, "processing_completed", status=doc.status, job_id=job.id,
                     details={"ms": doc.processing_ms, "invoices": len(invoices), "chunks": n_chunks, **stats,
                              "peak_memory_mb": job.peak_memory_mb})
        self.session.commit()


def run_job(job_id: uuid.UUID | str) -> str:
    """Process a job. Returns the final job status. Safe to call repeatedly (idempotent)."""
    job_uuid = uuid.UUID(str(job_id))
    with session_scope() as session:
        job = session.get(ProcessingJob, job_uuid)
        if job is None:
            log.error("job %s not found", job_id)
            return "MISSING"
        if job.status == JobStatus.COMPLETED.value:
            return job.status  # idempotency: duplicate delivery of a finished job
        doc = session.get(Document, job.document_id)
        if doc is None or doc.deleted_at is not None:
            job.status = JobStatus.FAILED.value
            job.error = "Document deleted"
            return job.status
        pipeline = Pipeline(session, job, doc)
        try:
            pipeline.run()
            return job.status
        except TransientPipelineError:
            session.rollback()
            raise
        except Exception as exc:
            session.rollback()
            job = session.get(ProcessingJob, job_uuid)
            doc = session.get(Document, job.document_id)  # type: ignore[union-attr]
            assert job is not None and doc is not None
            message = f"{type(exc).__name__}: {exc}"
            log.warning("job %s failed: %s", job_id, message)
            job.status = JobStatus.FAILED.value
            job.error = message[:2000]
            job.error_details = {"type": type(exc).__name__, "trace": traceback.format_exc()[-4000:]}
            job.finished_at = _now()
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = message[:2000]
            record_event(session, doc.id, "processing_failed", status="FAILED", job_id=job.id, message=message[:2000])
            return job.status


def mark_job_failed(job_id: uuid.UUID | str, message: str) -> None:
    """Used when retries are exhausted for a transient error."""
    with session_scope() as session:
        job = session.get(ProcessingJob, uuid.UUID(str(job_id)))
        if job is None:
            return
        job.status = JobStatus.FAILED.value
        job.error = message[:2000]
        job.finished_at = _now()
        doc = session.get(Document, job.document_id)
        if doc:
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = message[:2000]
            record_event(session, doc.id, "processing_failed", status="FAILED", job_id=job.id, message=message[:2000])
