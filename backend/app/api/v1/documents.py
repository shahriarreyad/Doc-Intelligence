"""Document endpoints: upload, list, detail, results, text, preview, reprocess, corrections."""
from __future__ import annotations

import io
import logging
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_user, require_reviewer, upload_rate_limit
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.db.session import get_db
from app.models import (
    Comparison,
    Correction,
    Document,
    DocumentStatus,
    ExtractedText,
    Invoice,
    ProcessingHistory,
    User,
    ValidationError,
)
from app.schemas.api import (
    ComparisonOut,
    CorrectionOut,
    CorrectionRequest,
    DocumentDetail,
    DocumentListItem,
    DocumentOut,
    DocumentResult,
    ExtractedTextOut,
    HistoryOut,
    InvoiceOut,
    JobOut,
    Page,
    PageWordsOut,
    UploadItem,
    UploadResponse,
)
from app.services.corrections import apply_corrections
from app.services.file_validation import validate_upload
from app.services.history import record_event
from app.services.jobs import create_job, dispatch
from app.storage import StorageError, get_storage, make_storage_key

log = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])


def get_document(db: Session, document_id: uuid.UUID) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.deleted_at is not None:
        raise not_found("Document")
    return doc


def comparison_out(c: Comparison, db: Session) -> ComparisonOut:
    out = ComparisonOut.model_validate(c)
    src, tgt = db.get(Document, c.source_document_id), db.get(Document, c.target_document_id)
    out.source_filename = src.filename if src else None
    out.target_filename = tgt.filename if tgt else None
    return out


# ------------------------------------------------------------------ upload
@router.post("/upload", response_model=UploadResponse, status_code=202, dependencies=[Depends(upload_rate_limit)])
async def upload_documents(
    files: list[UploadFile] = File(..., description="One or more PDF, image, XLSX, XLS or CSV files"),
    db: Session = Depends(get_db),
    user: User = Depends(require_reviewer),
) -> UploadResponse:
    """Accept a batch. Each file is validated, stored and queued independently: one bad file never blocks the rest."""
    settings = get_settings()
    if not files:
        raise AppError(400, "no_files", "No files were provided")
    if len(files) > settings.max_files_per_upload:
        raise AppError(413, "too_many_files", f"At most {settings.max_files_per_upload} files per upload")
    storage = get_storage()
    batch_id = uuid.uuid4()
    items: list[UploadItem] = []
    job_ids: list[uuid.UUID] = []

    for upload in files:
        name = upload.filename or "upload"
        try:
            data = await upload.read(settings.max_upload_bytes + 1)
            vf = validate_upload(name, data)
            key = make_storage_key(vf.extension)
            await run_in_threadpool(storage.put, key, data, vf.content_type)
            dup = db.scalars(select(Document.id).where(Document.sha256 == vf.sha256, Document.deleted_at.is_(None))
                             .order_by(Document.created_at).limit(1)).first()
            doc = Document(filename=vf.safe_name, storage_key=key, content_type=vf.content_type, file_type=vf.file_type,
                           size_bytes=vf.size, sha256=vf.sha256, status=DocumentStatus.PENDING.value, batch_id=batch_id,
                           uploaded_by_id=user.id, extra={"original_extension": vf.extension})
            db.add(doc)
            db.flush()
            record_event(db, doc.id, "uploaded", status="PENDING", user_id=user.id,
                         details={"size": vf.size, "sha256": vf.sha256, "duplicate_of": str(dup) if dup else None})
            job = create_job(db, doc, "process", user.id)
            db.commit()
            job_ids.append(job.id)
            items.append(UploadItem(filename=vf.safe_name, accepted=True, document_id=doc.id, job_id=job.id, duplicate_of=dup))
        except AppError as exc:
            db.rollback()
            items.append(UploadItem(filename=name, accepted=False, error={"code": exc.code, "message": exc.message}))
        except StorageError as exc:
            db.rollback()
            log.error("storage failure on upload: %s", exc)
            items.append(UploadItem(filename=name, accepted=False,
                                    error={"code": "storage_error", "message": "File could not be stored; please retry"}))
        finally:
            await upload.close()

    if job_ids:
        await run_in_threadpool(dispatch, job_ids)
    accepted = sum(1 for i in items if i.accepted)
    return UploadResponse(batch_id=batch_id, accepted=accepted, rejected=len(items) - accepted, items=items)


# ------------------------------------------------------------------ list / detail
SORTS = {"created_at": Document.created_at, "filename": Document.filename, "status": Document.status,
         "size_bytes": Document.size_bytes, "processing_ms": Document.processing_ms}


@router.get("", response_model=Page[DocumentListItem])
def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    status: str | None = None,
    file_type: str | None = None,
    document_class: str | None = None,
    review_status: str | None = None,
    batch_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200, description="Filename / invoice number / supplier contains"),
    sort: Literal["created_at", "filename", "status", "size_bytes", "processing_ms"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Page[DocumentListItem]:
    stmt = select(Document).where(Document.deleted_at.is_(None))
    if status:
        stmt = stmt.where(Document.status == status.upper())
    if file_type:
        stmt = stmt.where(Document.file_type == file_type)
    if document_class:
        stmt = stmt.where(Document.document_class == document_class)
    if review_status:
        stmt = stmt.where(Document.review_status == review_status.upper())
    if batch_id:
        stmt = stmt.where(Document.batch_id == batch_id)
    if q:
        like = f"%{q}%"
        inv_docs = select(Invoice.document_id).where(or_(Invoice.invoice_number.ilike(like), Invoice.supplier_name.ilike(like)))
        stmt = stmt.where(or_(Document.filename.ilike(like), Document.id.in_(inv_docs)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    col = SORTS[sort]
    stmt = stmt.order_by(desc(col) if order == "desc" else asc(col), Document.id).offset((page - 1) * page_size).limit(page_size)
    docs = list(db.scalars(stmt.options(selectinload(Document.invoices))))
    ids = [d.id for d in docs]
    counts = dict(db.execute(select(ValidationError.document_id, func.count()).where(ValidationError.document_id.in_(ids))
                             .group_by(ValidationError.document_id)).all()) if ids else {}
    items = []
    for d in docs:
        item = DocumentListItem.model_validate(d)
        inv = d.invoices[0] if d.invoices else None
        if inv:
            item.invoice_number, item.supplier_name = inv.invoice_number, inv.supplier_name
            item.total = f"{inv.total:.2f}" if inv.total is not None else None
            item.currency, item.validation_status = inv.currency, inv.validation_status
        item.issue_count = counts.get(d.id, 0)
        items.append(item)
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document_detail(document_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> DocumentDetail:
    doc = get_document(db, document_id)
    return DocumentDetail(**DocumentOut.model_validate(doc).model_dump(), metadata=doc.extra or {},
                          jobs=[JobOut.model_validate(j) for j in doc.jobs])


@router.get("/{document_id}/result", response_model=DocumentResult)
def get_result(document_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> DocumentResult:
    doc = get_document(db, document_id)
    invoices = list(db.scalars(select(Invoice).where(Invoice.document_id == doc.id).order_by(Invoice.record_index)
                               .options(selectinload(Invoice.line_items), selectinload(Invoice.validation_errors))))
    comps = list(db.scalars(select(Comparison).where(or_(Comparison.source_document_id == doc.id,
                                                         Comparison.target_document_id == doc.id))
                            .options(selectinload(Comparison.results)).order_by(Comparison.created_at.desc())))
    corrections = list(db.scalars(select(Correction).where(Correction.document_id == doc.id).order_by(Correction.created_at)))
    return DocumentResult(
        document=DocumentOut.model_validate(doc),
        invoices=[InvoiceOut.model_validate(i) for i in invoices],
        comparisons=[comparison_out(c, db) for c in comps],
        corrections=[CorrectionOut.model_validate(c) for c in corrections],
    )


@router.get("/{document_id}/text", response_model=list[ExtractedTextOut])
def get_text(document_id: uuid.UUID, page_from: int = Query(1, ge=1), page_to: int | None = Query(None, ge=1),
             db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[ExtractedText]:
    doc = get_document(db, document_id)
    stmt = select(ExtractedText).where(ExtractedText.document_id == doc.id, ExtractedText.page_number >= page_from)
    if page_to:
        stmt = stmt.where(ExtractedText.page_number <= page_to)
    return list(db.scalars(stmt.order_by(ExtractedText.page_number).limit(200)))


@router.get("/{document_id}/pages/{page_number}/words", response_model=PageWordsOut)
def get_page_words(document_id: uuid.UUID, page_number: int, db: Session = Depends(get_db),
                   _: User = Depends(get_current_user)) -> PageWordsOut:
    """Word-level layout (text, normalised box, confidence, line) for evidence highlighting."""
    doc = get_document(db, document_id)
    row = db.scalar(select(ExtractedText).where(ExtractedText.document_id == doc.id,
                                                ExtractedText.page_number == page_number))
    if row is None:
        raise not_found("Page")
    extra = row.extra or {}
    return PageWordsOut(page_number=row.page_number, source=row.source, aligned=not extra.get("orientation"),
                        words=list(extra.get("words") or []))


@router.get("/{document_id}/history", response_model=list[HistoryOut])
def get_history(document_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[ProcessingHistory]:
    doc = get_document(db, document_id)
    return list(db.scalars(select(ProcessingHistory).where(ProcessingHistory.document_id == doc.id)
                           .order_by(ProcessingHistory.created_at)))


@router.get("/{document_id}/file")
def download_file(document_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> Response:
    """Authenticated download of the original file (never served from a public URL)."""
    doc = get_document(db, document_id)
    try:
        data = get_storage().get(doc.storage_key)
    except StorageError as exc:
        raise AppError(503, "storage_unavailable", "Original file is not available") from exc
    return Response(content=data, media_type=doc.content_type, headers={
        "Content-Disposition": f'inline; filename="{doc.filename}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


@router.get("/{document_id}/pages/{page_number}/image")
def page_image(document_id: uuid.UUID, page_number: int, dpi: int = Query(110, ge=50, le=200),
               db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> Response:
    """Render a page (PDF page or image frame) as PNG for the document inspector."""
    doc = get_document(db, document_id)
    if doc.file_type not in ("pdf", "image"):
        raise AppError(400, "no_preview", "Preview is only available for PDF and image documents")
    try:
        data = get_storage().get(doc.storage_key)
    except StorageError as exc:
        raise AppError(503, "storage_unavailable", "Original file is not available") from exc
    try:
        if doc.file_type == "pdf":
            import fitz

            with fitz.open(stream=data, filetype="pdf") as pdf:
                if not 1 <= page_number <= pdf.page_count:
                    raise not_found("Page")
                png = pdf.load_page(page_number - 1).get_pixmap(dpi=dpi).tobytes("png")
        else:
            from PIL import Image, ImageOps, ImageSequence

            img = Image.open(io.BytesIO(data))
            frames = list(ImageSequence.Iterator(img))
            if not 1 <= page_number <= len(frames):
                raise not_found("Page")
            frame = ImageOps.exif_transpose(frames[page_number - 1].convert("RGB"))
            frame.thumbnail((1400, 1800))
            buf = io.BytesIO()
            frame.save(buf, format="PNG")
            png = buf.getvalue()
    except AppError:
        raise
    except Exception as exc:
        raise AppError(422, "preview_failed", f"Could not render page: {type(exc).__name__}") from exc
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


# ------------------------------------------------------------------ actions
@router.post("/{document_id}/reprocess", response_model=JobOut, status_code=202)
def reprocess(document_id: uuid.UUID, resume: bool = Query(False, description="Resume from the last page checkpoint"),
              db: Session = Depends(get_db), user: User = Depends(require_reviewer)) -> JobOut:
    """Start a new processing attempt. Earlier jobs, errors and history are preserved."""
    doc = get_document(db, document_id)
    if doc.status in (DocumentStatus.QUEUED.value, DocumentStatus.PROCESSING.value):
        raise AppError(409, "already_processing", "Document is already queued or processing")
    record_event(db, doc.id, "reprocess_requested", user_id=user.id,
                 details={"previous_status": doc.status, "previous_error": doc.error_message, "resume": resume})
    job = create_job(db, doc, "reprocess", user.id, resume=resume)
    db.commit()
    dispatch([job.id])
    db.refresh(job)
    return JobOut.model_validate(job)


@router.patch("/{document_id}/corrections", response_model=DocumentResult)
def correct(document_id: uuid.UUID, body: CorrectionRequest, db: Session = Depends(get_db),
            user: User = Depends(require_reviewer)) -> DocumentResult:
    """Edit extracted fields / line items and/or approve, reject or flag. Every change is audited."""
    doc = get_document(db, document_id)
    if body.invoice_id:
        inv = db.get(Invoice, body.invoice_id)
        if inv is None or inv.document_id != doc.id:
            raise not_found("Invoice")
    else:
        inv = db.scalars(select(Invoice).where(Invoice.document_id == doc.id).order_by(Invoice.record_index)).first()
        if inv is None:
            raise AppError(409, "no_extraction", "Document has no extracted record to correct")
    if not body.fields and not body.line_items and not body.action:
        raise AppError(422, "empty_correction", "Provide fields, line_items or an action")
    apply_corrections(db, doc, inv, fields=body.fields, line_items=body.line_items, action=body.action,
                      reason=body.reason, user_id=user.id)
    db.commit()
    db.expire_all()
    return get_result(document_id, db)


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_reviewer)) -> Response:
    """Soft delete: hidden from lists and search; file and audit trail retained."""
    doc = get_document(db, document_id)
    doc.deleted_at = datetime.now(UTC)
    record_event(db, doc.id, "deleted", user_id=user.id)
    db.commit()
    return Response(status_code=204)


@router.get("/{document_id}/jobs", response_model=list[JobOut])
def document_jobs(document_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)) -> list[JobOut]:
    doc = get_document(db, document_id)
    return [JobOut.model_validate(j) for j in doc.jobs]
