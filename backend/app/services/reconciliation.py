"""Duplicate detection and automatic cross-document reconciliation (DB layer)."""
from __future__ import annotations

import hashlib
import logging
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.extraction.normalization import invoice_number_key, money, party_key
from app.models import (
    Comparison,
    ComparisonResult,
    Document,
    Invoice,
    ValidationError,
)
from app.services.views import invoice_view
from app.verification.engine import ComparisonReport, VerificationEngine, text_similarity

log = logging.getLogger(__name__)
MAX_CANDIDATES = 25


def invoice_fingerprint(inv: Invoice) -> str | None:
    """Content fingerprint: supplier + invoice number + date + total. None if too little data."""
    parts = [party_key(inv.supplier_name) or "", invoice_number_key(inv.invoice_number) or "",
             inv.invoice_date.isoformat() if inv.invoice_date else "", f"{money(inv.total):.2f}" if inv.total is not None else ""]
    if sum(1 for p in parts if p) < 3:
        return None
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def document_text(doc: Document, limit: int = 8000) -> str:
    return "\n".join(t.text for t in doc.texts)[:limit]


def persist_comparison(
    session: Session,
    report: ComparisonReport,
    src_doc: Document,
    tgt_doc: Document,
    src_inv: Invoice | None,
    tgt_inv: Invoice | None,
    *,
    triggered_by: str = "auto",
    user_id: uuid.UUID | None = None,
) -> Comparison:
    comp = Comparison(
        comparison_type=report.comparison_type,
        source_document_id=src_doc.id,
        target_document_id=tgt_doc.id,
        source_invoice_id=src_inv.id if src_inv else None,
        target_invoice_id=tgt_inv.id if tgt_inv else None,
        status=report.status,
        relationship_type=report.relationship,
        match_strategy=report.match_strategy,
        similarity_score=report.similarity,
        requires_review=report.requires_review,
        triggered_by=triggered_by,
        created_by_id=user_id,
        summary=report.summary(),
    )
    for pos, r in enumerate(report.field_results):
        comp.results.append(ComparisonResult(position=pos, field=r.field, status=r.status, source_value=r.source_value,
                                             target_value=r.target_value, difference=r.difference,
                                             explanation=r.explanation))
    session.add(comp)
    return comp


def compare_invoices(session: Session, src_inv: Invoice, tgt_inv: Invoice, *, triggered_by: str = "user",
                     user_id: uuid.UUID | None = None) -> Comparison:
    src_doc, tgt_doc = src_inv.document, tgt_inv.document
    similarity = None
    if src_doc.file_type in ("pdf", "image") and tgt_doc.file_type in ("pdf", "image"):
        similarity = text_similarity(document_text(src_doc), document_text(tgt_doc))
    report = VerificationEngine().compare(
        invoice_view(src_inv), invoice_view(tgt_inv),
        source_file_type=src_doc.file_type, target_file_type=tgt_doc.file_type,
        source_class=src_inv.document_class, target_class=tgt_inv.document_class, text_similarity=similarity,
    )
    return persist_comparison(session, report, src_doc, tgt_doc, src_inv, tgt_inv, triggered_by=triggered_by, user_id=user_id)


def _candidate_invoices(session: Session, inv: Invoice) -> list[Invoice]:
    conds = []
    if inv.invoice_number_normalized:
        conds.append(Invoice.invoice_number_normalized == inv.invoice_number_normalized)
    if inv.fingerprint:
        conds.append(Invoice.fingerprint == inv.fingerprint)
    if inv.total is not None and inv.supplier_name and not inv.invoice_number_normalized:
        conds.append((Invoice.total == inv.total) & (Invoice.invoice_date == inv.invoice_date))
    if not conds:
        return []
    stmt = (
        select(Invoice)
        .join(Document, Document.id == Invoice.document_id)
        .where(or_(*conds), Invoice.document_id != inv.document_id, Document.deleted_at.is_(None))
        .options(selectinload(Invoice.line_items), selectinload(Invoice.document).selectinload(Document.texts))
        .order_by(Document.created_at)
        .limit(MAX_CANDIDATES)
    )
    return list(session.scalars(stmt))


def _add_issue(session: Session, inv: Invoice, rule: str, status: str, severity: str, explanation: str,
               expected: str | None = None, actual: str | None = None, difference: str | None = None,
               evidence: str | None = None) -> None:
    session.add(ValidationError(invoice_id=inv.id, document_id=inv.document_id, rule_id=rule, severity=severity,
                                status=status, field="document", expected=expected, actual=actual,
                                difference=difference, evidence=evidence, explanation=explanation))
    # a cross-document finding can only make the record's status worse, never better
    if _SEVERITY_ORDER.get(status, 0) > _SEVERITY_ORDER.get(inv.validation_status or "PASS", 0):
        inv.validation_status = status


_SEVERITY_ORDER = {"PASS": 0, "NOT_COMPARABLE": 0, "WARNING": 1, "NEEDS_REVIEW": 2, "FAIL": 3}


def detect_file_duplicate(session: Session, doc: Document) -> Document | None:
    stmt = (select(Document).where(Document.sha256 == doc.sha256, Document.id != doc.id, Document.deleted_at.is_(None))
            .order_by(Document.created_at).limit(1))
    return session.scalars(stmt).first()


def reconcile_document(session: Session, doc: Document) -> dict[str, int]:
    """Run duplicate detection and auto-reconciliation for every invoice of ``doc``.

    Existing automatic comparisons involving this document are replaced, so
    reprocessing is idempotent. User-created comparisons are kept.
    """
    old = session.scalars(select(Comparison).where(
        Comparison.triggered_by == "auto",
        or_(Comparison.source_document_id == doc.id, Comparison.target_document_id == doc.id),
    ))
    for c in old:
        session.delete(c)
    session.flush()

    stats = {"comparisons": 0, "mismatches": 0, "duplicates": 0}
    file_dup = detect_file_duplicate(session, doc)
    if file_dup is not None:
        doc.duplicate_of_id = file_dup.id
        stats["duplicates"] += 1
        for inv in doc.invoices:
            _add_issue(session, inv, "DUPLICATE_FILE", "NEEDS_REVIEW", "WARNING",
                       f"Identical file content was already uploaded as '{file_dup.filename}'",
                       expected=None, actual=str(file_dup.id), evidence=f"sha256 {doc.sha256[:16]}...")
            inv.requires_review = True

    seen_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for inv in doc.invoices:
        for cand in _candidate_invoices(session, inv):
            pair = (inv.id, cand.id)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            # older document is the source so reports read "original -> new"
            comp = compare_invoices(session, cand, inv, triggered_by="auto")
            stats["comparisons"] += 1
            rel = comp.relationship_type
            if comp.status == "MISMATCH":
                stats["mismatches"] += 1
                inv.requires_review = True
            if rel == "duplicate":
                stats["duplicates"] += 1
                if doc.duplicate_of_id is None:
                    doc.duplicate_of_id = cand.document_id
                _add_issue(session, inv, "DUPLICATE_INVOICE", "NEEDS_REVIEW", "WARNING",
                           f"Invoice {inv.invoice_number} from {inv.supplier_name} already exists in '{cand.document.filename}'",
                           actual=str(cand.document_id))
                inv.requires_review = True
            elif rel == "conflict":
                diffs = comp.summary.get("differences", [])
                _add_issue(session, inv, "CONFLICTING_INVOICE", "FAIL", "ERROR",
                           f"Invoice {inv.invoice_number} also appears in '{cand.document.filename}' with different values",
                           expected=", ".join(f"{d['field']}={d['source']}" for d in diffs[:4]),
                           actual=", ".join(f"{d['field']}={d['target']}" for d in diffs[:4]),
                           difference=next((d["difference"] for d in diffs if d["field"] == "total"), None))
            elif rel == "discrepancy":
                total_diff = next((d for d in comp.summary.get("differences", []) if d["field"] == "total"), None)
                _add_issue(session, inv, "RECONCILIATION_MISMATCH", "FAIL", "ERROR",
                           f"Reconciliation against '{cand.document.filename}' ({comp.comparison_type}) found mismatches: "
                           + ", ".join(comp.summary.get("mismatched_fields", [])),
                           expected=total_diff["source"] if total_diff else None,
                           actual=total_diff["target"] if total_diff else None,
                           difference=total_diff["difference"] if total_diff else None)
                # mark the counterpart for review as well
                cand.requires_review = True
    return stats
