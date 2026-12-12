"""Keyword (PostgreSQL full-text + indexed filters) and semantic (pgvector) search."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, DocumentEmbedding, ExtractedText, Invoice
from app.search.embeddings import cosine, get_embedding_provider

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


@dataclass
class SearchFilters:
    invoice_number: str | None = None
    supplier: str | None = None
    customer: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    min_total: Decimal | None = None
    max_total: Decimal | None = None
    currency: str | None = None
    file_type: str | None = None
    document_class: str | None = None
    status: str | None = None


@dataclass
class SearchHit:
    document_id: str
    filename: str
    score: float
    snippet: str | None
    page_number: int | None
    status: str
    file_type: str
    invoice: dict[str, Any] | None = None
    match: list[str] = field(default_factory=list)


def _invoice_summary(inv: Invoice | None) -> dict[str, Any] | None:
    if inv is None:
        return None
    return {"id": str(inv.id), "invoice_number": inv.invoice_number, "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else None,
            "supplier_name": inv.supplier_name, "customer_name": inv.customer_name,
            "total": f"{inv.total:.2f}" if inv.total is not None else None, "currency": inv.currency}


def _apply_filters(stmt: Select, f: SearchFilters) -> Select:
    conds = [Document.deleted_at.is_(None)]
    if f.invoice_number:
        key = re.sub(r"[^A-Za-z0-9]", "", f.invoice_number).upper()
        conds.append(Invoice.invoice_number_normalized.like(f"%{key}%"))
    if f.supplier:
        conds.append(Invoice.supplier_name.ilike(f"%{f.supplier}%"))
    if f.customer:
        conds.append(Invoice.customer_name.ilike(f"%{f.customer}%"))
    if f.date_from:
        conds.append(Invoice.invoice_date >= f.date_from)
    if f.date_to:
        conds.append(Invoice.invoice_date <= f.date_to)
    if f.min_total is not None:
        conds.append(Invoice.total >= f.min_total)
    if f.max_total is not None:
        conds.append(Invoice.total <= f.max_total)
    if f.currency:
        conds.append(Invoice.currency == f.currency.upper())
    if f.file_type:
        conds.append(Document.file_type == f.file_type)
    if f.document_class:
        conds.append(Document.document_class == f.document_class)
    if f.status:
        conds.append(Document.status == f.status)
    return stmt.where(and_(*conds))


def _snippet(text_value: str, query: str, width: int = 180) -> str:
    if not text_value:
        return ""
    lowered = text_value.lower()
    pos = -1
    for term in query.lower().split():
        pos = lowered.find(term)
        if pos >= 0:
            break
    start = max(0, pos - width // 3) if pos >= 0 else 0
    return " ".join(text_value[start:start + width].split())


def keyword_search(session: Session, query: str | None, filters: SearchFilters, limit: int = 20,
                   offset: int = 0) -> tuple[list[SearchHit], int]:
    settings = get_settings()
    base = select(Document, Invoice).outerjoin(Invoice, Invoice.document_id == Document.id)
    base = _apply_filters(base, filters)
    q = (query or "").strip()
    rank_col = None
    if q:
        like = f"%{q}%"
        field_match = or_(Invoice.invoice_number.ilike(like), Invoice.supplier_name.ilike(like),
                          Invoice.customer_name.ilike(like), Document.filename.ilike(like))
        if settings.is_postgres:
            tsq = func.websearch_to_tsquery("simple", q)
            text_match = select(ExtractedText.document_id).where(
                func.to_tsvector("simple", ExtractedText.text).op("@@")(tsq)).scalar_subquery()
            rank_col = func.coalesce(select(func.max(func.ts_rank(func.to_tsvector("simple", ExtractedText.text), tsq)))
                                     .where(ExtractedText.document_id == Document.id).scalar_subquery(), 0)
        else:
            text_match = select(ExtractedText.document_id).where(ExtractedText.text.ilike(like)).scalar_subquery()
        base = base.where(or_(field_match, Document.id.in_(text_match)))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    order = [rank_col.desc()] if rank_col is not None else []
    rows = session.execute(base.order_by(*order, Document.created_at.desc()).limit(limit).offset(offset)).all()

    hits: list[SearchHit] = []
    for doc, inv in rows:
        snippet, page = None, None
        if q:
            t = session.scalars(select(ExtractedText).where(ExtractedText.document_id == doc.id,
                                                            ExtractedText.text.ilike(f"%{q.split()[0]}%")).limit(1)).first()
            if t:
                snippet, page = _snippet(t.text, q), t.page_number
        matched = []
        if q and inv is not None:
            for name in ("invoice_number", "supplier_name", "customer_name"):
                v = getattr(inv, name)
                if v and q.lower() in v.lower():
                    matched.append(name)
        if snippet:
            matched.append("text")
        hits.append(SearchHit(str(doc.id), doc.filename, 1.0, snippet, page, doc.status, doc.file_type,
                              _invoice_summary(inv), matched))
    return hits, total


def _month_hint(query: str) -> int | None:
    lowered = query.lower()
    for i, m in enumerate(MONTHS, start=1):
        if re.search(rf"\b({m}|{m[:3]})\b", lowered):
            return i
    return None


def semantic_search(session: Session, query: str, filters: SearchFilters, limit: int = 20) -> dict[str, Any]:
    provider = get_embedding_provider()
    if provider is None or not query.strip():
        return {"available": False, "reason": "Embeddings disabled (EMBEDDING_PROVIDER=none)", "results": []}
    qvec = provider.embed([query])[0]
    settings = get_settings()
    candidates: list[tuple[DocumentEmbedding, float]] = []
    allowed = select(Document.id).outerjoin(Invoice, Invoice.document_id == Document.id)
    allowed = _apply_filters(allowed, filters)
    allowed_ids = select(allowed.subquery().c.id)

    if settings.is_postgres:
        vec_literal = "[" + ",".join(f"{v:.6f}" for v in qvec) + "]"
        stmt = (
            select(DocumentEmbedding, text("embedding <=> CAST(:qvec AS vector) AS distance"))
            .where(DocumentEmbedding.document_id.in_(allowed_ids), DocumentEmbedding.embedding_model == provider.model)
            .order_by(text("distance"))
            .limit(limit * 8)
        )
        for emb, dist in session.execute(stmt, {"qvec": vec_literal}).all():
            candidates.append((emb, 1 - float(dist)))
    else:
        rows = session.scalars(select(DocumentEmbedding).where(DocumentEmbedding.document_id.in_(allowed_ids),
                                                               DocumentEmbedding.embedding_model == provider.model).limit(20000))
        candidates = sorted(((e, cosine(qvec, e.embedding)) for e in rows), key=lambda x: -x[1])[: limit * 8]

    month = _month_hint(query)
    best: dict[str, tuple[DocumentEmbedding, float]] = {}
    for emb, score in candidates:
        key = str(emb.document_id)
        if key not in best or score > best[key][1]:
            best[key] = (emb, score)
    results = []
    for key, (emb, score) in best.items():
        doc = session.get(Document, emb.document_id)
        if doc is None:
            continue
        inv = doc.invoices[0] if doc.invoices else None
        boosted = score
        if month and inv is not None and inv.invoice_date and inv.invoice_date.month == month:
            boosted += 0.15  # metadata boost for an explicit month in the query
        results.append(SearchHit(key, doc.filename, round(boosted, 4), _snippet(emb.content, query), emb.page_number,
                                 doc.status, doc.file_type, _invoice_summary(inv), ["semantic"] + (["month"] if boosted != score else [])))
    results.sort(key=lambda h: -h.score)
    return {"available": True, "semantic": provider.semantic, "model": provider.model,
            "note": None if provider.semantic else "Local hashing embeddings: lexical similarity, not true semantic search. "
                                                   "Set EMBEDDING_PROVIDER=openai for semantic retrieval.",
            "results": [h.__dict__ for h in results[:limit]]}
