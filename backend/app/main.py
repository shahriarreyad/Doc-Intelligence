"""FastAPI application factory."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text

from app.api.deps import client_key, get_current_user, limiter
from app.api.v1 import analytics, auth, documents, jobs, review, search, verification
from app.core.config import get_settings
from app.core.errors import AppError, install_error_handlers
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import get_engine, session_scope
from app.models import User, UserRole

log = logging.getLogger("documind")


def bootstrap_admin() -> None:
    s = get_settings()
    if not (s.bootstrap_admin_email and s.bootstrap_admin_password):
        return
    with session_scope() as session:
        exists = session.scalars(select(User).where(func.lower(User.email) == s.bootstrap_admin_email.lower())).first()
        if exists is None:
            session.add(User(email=s.bootstrap_admin_email.lower(), full_name="Administrator",
                             hashed_password=hash_password(s.bootstrap_admin_password), role=UserRole.ADMIN.value))
            log.info("bootstrap admin account created")


def bootstrap_demo_account() -> None:
    """Create the public demo reviewer if configured. An existing account is never modified."""
    s = get_settings()
    if not (s.demo_account_email and s.demo_account_password):
        return
    with session_scope() as session:
        exists = session.scalars(select(User).where(func.lower(User.email) == s.demo_account_email.lower())).first()
        if exists is None:
            session.add(User(email=s.demo_account_email.lower(), full_name="Demo Reviewer",
                             hashed_password=hash_password(s.demo_account_password), role=UserRole.REVIEWER.value))
            log.info("demo reviewer account created")


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    s = get_settings()
    if s.environment == "production" and s.secret_key.startswith("dev-"):
        raise RuntimeError("SECRET_KEY must be set in production")
    try:
        bootstrap_admin()
        bootstrap_demo_account()
    except Exception as exc:  # DB may not be migrated yet; readiness probe will report it
        log.warning("bootstrap admin skipped: %s", exc)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="DocuMind AI API",
        version="1.0.0",
        description="Intelligent document processing, financial verification and reconciliation.",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # noqa: ANN001
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        start = time.perf_counter()
        if request.url.path.startswith(s.api_prefix):
            try:
                limiter.check(f"api:{client_key(request)}", s.rate_limit_per_minute)
            except AppError as exc:
                retry = (exc.details or {}).get("retry_after") if isinstance(exc.details, dict) else None
                return JSONResponse(status_code=429, content={"error": {"code": exc.code, "message": exc.message,
                                                                        "details": exc.details}},
                                    headers={"Retry-After": str(retry)} if retry else None)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith(s.api_prefix):
            log.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code,
                     (time.perf_counter() - start) * 1000, extra={"request_id": request_id})
        return response

    api = APIRouter(prefix=s.api_prefix)
    for r in (auth.router, documents.router, jobs.router, verification.router, search.router, analytics.router,
              review.router):
        api.include_router(r)

    @api.get("/system/info", tags=["system"])
    def system_info(_: User = Depends(get_current_user)) -> dict[str, Any]:
        from app.processors.ocr import paddle_available, tesseract_available

        return {
            "environment": s.environment,
            "llm": {"provider": s.llm_provider, "model": s.openai_model if s.llm_provider.startswith("openai") else None,
                    "configured": bool(s.openai_api_key) if s.llm_provider.startswith("openai") else True,
                    "fallback_to_heuristic": s.llm_fallback_to_heuristic,
                    "is_real_llm": s.llm_provider in ("openai", "openai_compatible")},
            "embeddings": {"provider": s.embedding_provider, "model": s.embedding_model if s.embedding_provider == "openai"
                           else f"hashing-bow-{s.embedding_dim}", "dim": s.embedding_dim,
                           "semantic": s.embedding_provider == "openai"},
            "ocr": {"primary": s.ocr_primary_engine, "fallbacks": s.ocr_fallback_list,
                    "tesseract_available": tesseract_available(), "paddle_available": paddle_available(), "dpi": s.ocr_dpi},
            "queue": {"mode": s.queue_mode, "concurrency": s.worker_concurrency},
            "storage": {"backend": s.storage_backend},
            "limits": {"max_upload_mb": s.max_upload_mb, "max_files_per_upload": s.max_files_per_upload,
                       "pdf_page_batch_size": s.pdf_page_batch_size, "max_pages_per_document": s.max_pages_per_document,
                       "llm_max_pages_for_extraction": s.llm_max_pages_for_extraction,
                       "llm_max_input_chars": s.llm_max_input_chars},
            "validation": {"money_tolerance": s.money_tolerance, "relative_tolerance": s.money_relative_tolerance},
        }

    app.include_router(api)

    @app.get("/healthz", tags=["system"])
    def healthz() -> dict[str, str]:
        """Liveness: the process is up."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["system"])
    def readyz() -> JSONResponse:
        """Readiness: database, storage and (in celery mode) the broker are reachable."""
        checks: dict[str, str] = {}
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
                conn.execute(text("SELECT 1 FROM documents LIMIT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {type(exc).__name__}"
        try:
            from app.storage import get_storage

            checks["storage"] = "ok" if get_storage().healthcheck() else "error"
        except Exception as exc:
            checks["storage"] = f"error: {type(exc).__name__}"
        if s.queue_mode == "celery":
            try:
                import redis

                redis.Redis.from_url(s.redis_url, socket_connect_timeout=2).ping()
                checks["broker"] = "ok"
            except Exception as exc:
                checks["broker"] = f"error: {type(exc).__name__}"
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse(status_code=200 if ok else 503, content={"status": "ready" if ok else "not_ready", "checks": checks})

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {"name": s.app_name, "docs": "/docs"}

    return app


app = create_app()
