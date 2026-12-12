"""Upload validation: size, extension, magic-byte signature and safe names."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.errors import AppError

# extension -> (file_type, canonical content type)
ALLOWED: dict[str, tuple[str, str]] = {
    "pdf": ("pdf", "application/pdf"),
    "jpg": ("image", "image/jpeg"),
    "jpeg": ("image", "image/jpeg"),
    "png": ("image", "image/png"),
    "tif": ("image", "image/tiff"),
    "tiff": ("image", "image/tiff"),
    "xlsx": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "xls": ("xls", "application/vnd.ms-excel"),
    "csv": ("csv", "text/csv"),
}


@dataclass(frozen=True)
class ValidatedFile:
    safe_name: str
    extension: str
    file_type: str
    content_type: str
    size: int
    sha256: str


def safe_filename(name: str) -> str:
    """Strip directories and unsafe characters; keep it human readable."""
    name = name.replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(" .")
    return (name or "upload")[:200]


def _signature_matches(ext: str, data: bytes) -> bool:
    head = data[:16]
    if ext == "pdf":
        return b"%PDF-" in data[:1024]
    if ext in ("jpg", "jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("tif", "tiff"):
        return head.startswith(b"II*\x00") or head.startswith(b"MM\x00*")
    if ext == "xlsx":
        return head.startswith(b"PK\x03\x04")
    if ext == "xls":
        return head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    if ext == "csv":
        sample = data[:4096]
        if b"\x00" in sample and not sample.startswith((b"\xff\xfe", b"\xfe\xff")):
            return False  # binary content pretending to be CSV
        return True
    return False


def validate_upload(filename: str, data: bytes) -> ValidatedFile:
    settings = get_settings()
    safe = safe_filename(filename or "upload")
    ext = safe.rsplit(".", 1)[-1].lower() if "." in safe else ""
    if ext not in ALLOWED:
        raise AppError(415, "unsupported_file_type", f"File type '.{ext}' is not supported", {"filename": safe})
    if len(data) == 0:
        raise AppError(400, "empty_file", "File is empty", {"filename": safe})
    if len(data) > settings.max_upload_bytes:
        raise AppError(413, "file_too_large", f"File exceeds {settings.max_upload_mb} MB", {"filename": safe})
    if not _signature_matches(ext, data):
        raise AppError(
            415, "signature_mismatch", "File content does not match its extension", {"filename": safe, "extension": ext}
        )
    file_type, content_type = ALLOWED[ext]
    return ValidatedFile(
        safe_name=safe,
        extension=ext,
        file_type=file_type,
        content_type=content_type,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )
