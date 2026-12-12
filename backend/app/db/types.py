"""Portable column types: PostgreSQL in production, SQLite for fast unit tests."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import JSON, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator, UserDefinedType

from app.core.config import get_settings

# JSONB on Postgres, JSON elsewhere
JSONType = JSON().with_variant(JSONB(), "postgresql")


class _PgVector(UserDefinedType):
    cache_ok = True

    def __init__(self, dim: int):
        self.dim = dim

    def get_col_spec(self, **kw: Any) -> str:
        return f"vector({self.dim})"


class Embedding(TypeDecorator):
    """pgvector `vector(n)` on PostgreSQL, JSON text list elsewhere."""

    impl = Text
    cache_ok = True

    def __init__(self, dim: int | None = None):
        super().__init__()
        self.dim = dim or get_settings().embedding_dim

    def load_dialect_impl(self, dialect):  # type: ignore[override]
        if dialect.name == "postgresql":
            return dialect.type_descriptor(_PgVector(self.dim))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):  # type: ignore[override]
        if value is None:
            return None
        values = [float(v) for v in value]
        if dialect.name == "postgresql":
            return "[" + ",".join(f"{v:.6f}" for v in values) + "]"
        return json.dumps(values)

    def process_result_value(self, value, dialect):  # type: ignore[override]
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("["):
                return [float(v) for v in json.loads(value)] if dialect.name != "postgresql" else [
                    float(v) for v in value.strip("[]").split(",") if v
                ]
        return [float(v) for v in value]
