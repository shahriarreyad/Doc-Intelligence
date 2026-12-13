"""Application configuration loaded from environment variables.

All behaviour that differs between local development, CI and production is
controlled here. Nothing secret has a real default value.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- general -----------------------------------------------------------
    app_name: str = "DocuMind AI"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = False
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # --- security ----------------------------------------------------------
    secret_key: str = Field(default="dev-insecure-change-me", min_length=8)
    access_token_expire_minutes: int = 60 * 12
    bootstrap_admin_email: str | None = "admin@documind.local"
    bootstrap_admin_password: str | None = None  # admin is only created when set
    # Public demo account (reviewer role). Created at startup when both are set; the login page
    # shows these credentials via GET /auth/demo. Leave unset to disable.
    demo_account_email: str | None = None
    demo_account_password: str | None = None
    allow_registration: bool = True
    rate_limit_per_minute: int = 120
    upload_rate_limit_per_minute: int = 30

    # --- database ----------------------------------------------------------
    database_url: str = "sqlite:///./documind_dev.db"
    db_pool_size: int = 5
    db_echo: bool = False

    # --- queue -------------------------------------------------------------
    # celery  -> enqueue to Redis, a separate worker processes jobs
    # local   -> in-process background thread (development without Redis)
    # inline  -> run synchronously (tests only)
    queue_mode: Literal["celery", "local", "inline"] = "local"
    redis_url: str = "redis://localhost:6379/0"
    celery_task_time_limit: int = 60 * 60
    celery_task_soft_time_limit: int = 55 * 60
    worker_concurrency: int = 2
    max_job_attempts: int = 3

    # --- storage -----------------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: str = str(BACKEND_DIR / "storage")
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None  # e.g. https://<project>.supabase.co/storage/v1/s3
    s3_region: str = "us-east-1"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_prefix: str = "documents"

    # --- uploads -----------------------------------------------------------
    max_upload_mb: int = 100
    max_files_per_upload: int = 50

    # --- OCR ---------------------------------------------------------------
    ocr_primary_engine: Literal["tesseract", "paddle"] = "tesseract"
    ocr_fallback_engines: str = "paddle"
    tesseract_cmd: str | None = None
    tesseract_lang: str = "eng"
    ocr_dpi: int = 200
    ocr_min_confidence: float = 60.0
    # word boxes (text, box, confidence, line) are stored for the first N pages for evidence highlighting
    evidence_word_pages: int = 50
    scanned_page_min_chars: int = 40

    # --- large document handling ------------------------------------------
    pdf_page_batch_size: int = 25
    pdf_table_extraction_max_pages: int = 20
    max_pages_per_document: int = 2000
    llm_max_input_chars: int = 24000
    llm_max_pages_for_extraction: int = 6

    # --- AI provider -------------------------------------------------------
    # heuristic -> deterministic rule-based local extractor (NOT an LLM)
    # openai / openai_compatible -> real LLM over HTTP
    # mock -> deterministic test provider (unit tests only)
    llm_provider: Literal["heuristic", "openai", "openai_compatible", "mock"] = "heuristic"
    llm_fallback_to_heuristic: bool = True
    # auto: LLM when a provider is configured, otherwise deterministic rules (previous behaviour)
    # deterministic: rules only (invoice / receipt / spreadsheet), never calls an LLM
    # llm: LLM only (falls back to rules only if LLM_FALLBACK_TO_HEURISTIC)
    # hybrid: run both; agreeing fields are corroborated, disagreeing fields are marked CONFLICTED
    extraction_mode: Literal["auto", "deterministic", "llm", "hybrid"] = "auto"
    # trained receipt-total ranker (app/ml/total_ranker.py); falls back to the receipt rules when disabled or missing
    total_model_enabled: bool = True
    total_model_path: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4.1-mini"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_temperature: float = 0.0
    llm_input_cost_per_1k: float = 0.0004
    llm_output_cost_per_1k: float = 0.0016

    # --- embeddings --------------------------------------------------------
    # openai -> real semantic embeddings; hashing -> local lexical hashing vectors
    embedding_provider: Literal["openai", "hashing", "none"] = "hashing"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 384
    embedding_chunk_chars: int = 1500
    embedding_chunk_overlap: int = 200

    # --- validation --------------------------------------------------------
    money_tolerance: str = "0.02"
    money_relative_tolerance: str = "0"  # absolute tolerance only by default; financial gaps must not hide in a percentage
    near_duplicate_threshold: float = 92.0

    @field_validator("database_url")
    @classmethod
    def _normalise_db_url(cls, value: str) -> str:
        # Render/Heroku style URLs -> psycopg3 driver
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://"):]
        if value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value[len("postgresql://"):]
        return value

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ocr_fallback_list(self) -> list[str]:
        return [e.strip() for e in self.ocr_fallback_engines.split(",") if e.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
