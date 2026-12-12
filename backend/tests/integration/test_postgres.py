"""PostgreSQL-only behaviour: full-text ranking, pgvector similarity, migrations."""
from __future__ import annotations

from sqlalchemy import text

from app.db.session import get_engine
from tests import factories as F
from tests.conftest import requires_postgres
from tests.integration.test_api import API, upload

pytestmark = requires_postgres


def test_pgvector_extension_and_indexes_exist(client):
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT extname FROM pg_extension WHERE extname='vector'")).scalar() == "vector"
        idx = {r[0] for r in conn.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname='public'"))}
    assert {"ix_extracted_texts_fts", "ix_document_embeddings_hnsw", "ix_invoices_number_norm"} <= idx


def test_fulltext_and_vector_search_on_postgres(client, admin_headers):
    a, b = F.invoice(61), F.invoice(62)
    a.line_items[0]["description"] = "Laptop 14in business model"
    upload(client, admin_headers, ("a.pdf", F.pdf_bytes(a)), ("b.pdf", F.pdf_bytes(b)))
    r = client.get(f"{API}/search", params={"q": "laptop"}, headers=admin_headers).json()
    assert r["total"] >= 1 and any(h["invoice"]["invoice_number"] == a.invoice_number for h in r["results"])
    r = client.get(f"{API}/search", params={"q": "laptop business", "mode": "semantic"}, headers=admin_headers).json()
    assert r["mode"] == "semantic" and r["results"][0]["invoice"]["invoice_number"] == a.invoice_number
    with get_engine().connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM document_embeddings")).scalar()
    assert n >= 2
