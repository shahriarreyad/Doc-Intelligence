"""Object storage abstraction.

* ``LocalStorage``  - filesystem, for development and tests only.
* ``S3Storage``     - any S3-compatible service (AWS S3, Supabase Storage S3
  endpoint, Cloudflare R2, MinIO). Use this in production: Render's disk is
  ephemeral.
"""
from __future__ import annotations

import logging
import os
import secrets
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings

log = logging.getLogger(__name__)


class StorageError(RuntimeError):
    """Raised when the storage backend cannot read or write an object."""


def make_storage_key(extension: str) -> str:
    """Randomised, non-guessable key that never contains the user's filename."""
    now = datetime.now(UTC)
    ext = extension.lower().lstrip(".")
    return f"{now:%Y/%m/%d}/{secrets.token_hex(16)}.{ext}"


class Storage(ABC):
    name: str

    @abstractmethod
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def get(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    def healthcheck(self) -> bool:
        return True


class LocalStorage(Storage):
    name = "local"

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:  # path traversal guard
            raise StorageError("Invalid storage key")
        return path

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".part")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        except OSError as exc:
            raise StorageError(f"Local write failed: {exc.strerror}") from exc

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except OSError as exc:
            raise StorageError(f"Local read failed: {exc.strerror}") from exc

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Local delete failed: {exc.strerror}") from exc

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def healthcheck(self) -> bool:
        return os.access(self.root, os.W_OK)


class S3Storage(Storage):
    name = "s3"

    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        s = get_settings()
        if not s.s3_bucket:
            raise StorageError("S3_BUCKET must be set when STORAGE_BACKEND=s3")
        self.bucket = s.s3_bucket
        self.prefix = s.s3_prefix.strip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url,
            region_name=s.s3_region,
            aws_access_key_id=s.s3_access_key_id,
            aws_secret_access_key=s.s3_secret_access_key,
            config=Config(retries={"max_attempts": 5, "mode": "standard"}, s3={"addressing_style": "path"}),
        )

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self.client.put_object(Bucket=self.bucket, Key=self._key(key), Body=data, ContentType=content_type)
        except Exception as exc:  # botocore raises many types
            raise StorageError(f"S3 upload failed: {type(exc).__name__}") from exc

    def get(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self._key(key))["Body"].read()
        except Exception as exc:
            raise StorageError(f"S3 download failed: {type(exc).__name__}") from exc

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._key(key))
        except Exception as exc:
            raise StorageError(f"S3 delete failed: {type(exc).__name__}") from exc

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            return True
        except Exception:
            return False

    def healthcheck(self) -> bool:
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return True
        except Exception:
            return False


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "s3":
        return S3Storage()
    if s.environment == "production":
        log.warning("STORAGE_BACKEND=local in production: files will be lost when the instance restarts")
    return LocalStorage(s.local_storage_path)
