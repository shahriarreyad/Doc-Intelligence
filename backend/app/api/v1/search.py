"""Search endpoint: keyword (default) or semantic."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services.search import SearchFilters, keyword_search, semantic_search

router = APIRouter(tags=["search"])


@router.get("/search")
def search(
    q: str | None = Query(None, max_length=500),
    mode: Literal["keyword", "semantic"] = "keyword",
    invoice_number: str | None = None,
    supplier: str | None = None,
    customer: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_total: Decimal | None = None,
    max_total: Decimal | None = None,
    currency: str | None = Query(None, min_length=3, max_length=3),
    file_type: str | None = None,
    document_class: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    filters = SearchFilters(invoice_number, supplier, customer, date_from, date_to, min_total, max_total, currency,
                            file_type, document_class, status.upper() if status else None)
    if mode == "semantic":
        result = semantic_search(db, q or "", filters, limit=page_size)
        if not result["available"]:
            hits, total = keyword_search(db, q, filters, page_size, 0)
            return {"mode": "keyword", "fallback_reason": result["reason"], "total": total,
                    "results": [h.__dict__ for h in hits]}
        return {"mode": "semantic", "total": len(result["results"]), **result}
    hits, total = keyword_search(db, q, filters, page_size, (page - 1) * page_size)
    return {"mode": "keyword", "total": total, "page": page, "page_size": page_size, "results": [h.__dict__ for h in hits]}
