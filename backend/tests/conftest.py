"""Test configuration.

Unit and API tests run against SQLite with QUEUE_MODE=inline and the
heuristic extractor, so no network, Redis or API key is needed. Tests that
need PostgreSQL + pgvector are marked ``postgres`` and only run when
TEST_DATABASE_URL is set.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="documind-test-"))
os.environ.update({
    "ENVIRONMENT": "test",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "QUEUE_MODE": "inline",
    "STORAGE_BACKEND": "local",
    "LOCAL_STORAGE_PATH": str(_TMP / "storage"),
    "LLM_PROVIDER": "heuristic",
    "EMBEDDING_PROVIDER": "hashing",
    "RATE_LIMIT_PER_MINUTE": "100000",
    "UPLOAD_RATE_LIMIT_PER_MINUTE": "100000",
    "BOOTSTRAP_ADMIN_PASSWORD": "",
    "SECRET_KEY": "test-secret-key-123",
})

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import get_engine, reset_engine  # noqa: E402
from app.models import Base  # noqa: E402
from app.processors.ocr import tesseract_available  # noqa: E402

requires_tesseract = pytest.mark.skipif(not tesseract_available(), reason="tesseract binary not installed")
requires_postgres = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")


@pytest.fixture(scope="session", autouse=True)
def _database():
    get_settings.cache_clear()
    reset_engine()
    if get_settings().is_postgres:
        # exercise the real migrations (pgvector extension, FTS + HNSW indexes)
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(ROOT / "backend" / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
    else:
        Base.metadata.create_all(get_engine())
    yield
    reset_engine()


@pytest.fixture()
def clean_db():
    """Empty all tables (API tests)."""
    engine = get_engine()
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    from app.api.deps import limiter

    limiter.reset()
    yield


@pytest.fixture()
def client(clean_db):
    from app.main import app

    with TestClient(app) as c:
        yield c


def _register(client: TestClient, email: str, password: str = "password123") -> dict:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Test"})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def admin_headers(client) -> dict[str, str]:
    data = _register(client, "admin@example.com")
    assert data["user"]["role"] == "admin"
    return {"Authorization": f"Bearer {data['access_token']}"}


@pytest.fixture()
def viewer_headers(client, admin_headers) -> dict[str, str]:
    data = _register(client, "viewer@example.com")
    uid = data["user"]["id"]
    r = client.patch(f"/api/v1/auth/users/{uid}/role", json={"role": "viewer"}, headers=admin_headers)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {data['access_token']}"}
