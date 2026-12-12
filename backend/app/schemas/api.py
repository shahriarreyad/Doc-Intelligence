"""API request/response models."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_serializer

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _money(v: Decimal | None) -> str | None:
    return None if v is None else f"{v:.2f}"


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- auth
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    is_active: bool


# ---------------------------------------------------------------- documents
class JobOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    job_type: str
    status: str
    attempt: int
    stage: str | None
    progress: float
    pages_total: int | None
    pages_done: int
    checkpoint: dict[str, Any] | None
    error: str | None
    peak_memory_mb: float | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class DocumentOut(ORM):
    id: uuid.UUID
    filename: str
    content_type: str
    file_type: str
    size_bytes: int
    sha256: str
    page_count: int | None
    is_scanned: bool | None
    document_class: str | None
    status: str
    review_status: str
    processing_mode: str | None
    extraction_version: str | None
    error_message: str | None
    batch_id: uuid.UUID | None
    duplicate_of_id: uuid.UUID | None
    processing_ms: int | None
    created_at: datetime
    updated_at: datetime
    processing_completed_at: datetime | None


class DocumentListItem(DocumentOut):
    invoice_number: str | None = None
    supplier_name: str | None = None
    total: str | None = None
    currency: str | None = None
    validation_status: str | None = None
    issue_count: int = 0


class DocumentDetail(DocumentOut):
    model_config = ConfigDict(from_attributes=False)
    metadata: dict[str, Any] = Field(default_factory=dict)
    jobs: list[JobOut] = Field(default_factory=list)


class UploadItem(BaseModel):
    filename: str
    accepted: bool
    document_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    duplicate_of: uuid.UUID | None = None
    error: dict[str, Any] | None = None


class UploadResponse(BaseModel):
    batch_id: uuid.UUID
    accepted: int
    rejected: int
    items: list[UploadItem]


class ExtractedTextOut(ORM):
    page_number: int
    sheet_name: str | None
    source: str
    text: str
    char_count: int
    ocr_confidence: float | None
    error: str | None


class PageWordsOut(BaseModel):
    """Word boxes of one page, normalised to 0..1 of the page as rendered by ``/pages/{n}/image``.

    ``aligned`` is false when the OCR ran on a rotated copy of the image (auto
    orientation), in which case boxes do not line up with the preview.
    """

    page_number: int
    source: str
    aligned: bool
    words: list[dict[str, Any]]


class LineItemOut(ORM):
    id: uuid.UUID
    position: int
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    amount: Decimal | None
    tax: Decimal | None
    source_page: int | None
    evidence: str | None

    @field_serializer("unit_price", "amount", "tax")
    def _m(self, v: Decimal | None) -> str | None:
        return _money(v)

    @field_serializer("quantity")
    def _q(self, v: Decimal | None) -> str | None:
        return None if v is None else f"{v.normalize():f}"


class ValidationErrorOut(ORM):
    id: uuid.UUID
    rule_id: str
    severity: str
    status: str
    field: str | None
    expected: str | None
    actual: str | None
    difference: str | None
    evidence: str | None
    explanation: str


class InvoiceOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    record_index: int
    document_class: str | None
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    tax_rate: Decimal | None
    discount: Decimal | None
    shipping: Decimal | None
    other_charges: Decimal | None
    total: Decimal | None
    extraction_method: str
    model_name: str | None
    prompt_version: str | None
    extraction_version: str | None
    confidence: float | None
    field_evidence: dict[str, Any]
    field_confidence: dict[str, Any]
    missing_fields: list[str]
    quality: dict[str, Any]
    llm_usage: dict[str, Any] | None
    validation_status: str | None
    requires_review: bool
    review_status: str
    is_corrected: bool
    line_items: list[LineItemOut]
    validation_errors: list[ValidationErrorOut]

    @field_serializer("subtotal", "tax", "discount", "shipping", "other_charges", "total")
    def _m(self, v: Decimal | None) -> str | None:
        return _money(v)

    @field_serializer("tax_rate")
    def _r(self, v: Decimal | None) -> str | None:
        return None if v is None else f"{v.normalize():f}"


class CorrectionOut(ORM):
    id: uuid.UUID
    invoice_id: uuid.UUID
    user_id: uuid.UUID | None
    action: str
    field_path: str | None
    old_value: str | None
    new_value: str | None
    reason: str | None
    created_at: datetime


class ComparisonResultOut(ORM):
    field: str
    status: str
    source_value: str | None
    target_value: str | None
    difference: str | None
    explanation: str | None


class ComparisonOut(ORM):
    id: uuid.UUID
    comparison_type: str
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID
    source_invoice_id: uuid.UUID | None
    target_invoice_id: uuid.UUID | None
    status: str
    relationship_type: str | None
    match_strategy: str | None
    similarity_score: float | None
    requires_review: bool
    review_status: str
    triggered_by: str
    summary: dict[str, Any]
    created_at: datetime
    results: list[ComparisonResultOut] = Field(default_factory=list)
    source_filename: str | None = None
    target_filename: str | None = None


class DocumentResult(BaseModel):
    document: DocumentOut
    invoices: list[InvoiceOut]
    comparisons: list[ComparisonOut]
    corrections: list[CorrectionOut]


class HistoryOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    job_id: uuid.UUID | None
    user_id: uuid.UUID | None
    event: str
    status: str | None
    message: str | None
    details: dict[str, Any] | None
    created_at: datetime
    filename: str | None = None


class CorrectionRequest(BaseModel):
    invoice_id: uuid.UUID | None = Field(default=None, description="Defaults to the document's first record")
    fields: dict[str, Any] = Field(default_factory=dict)
    line_items: list[dict[str, Any]] | None = None
    action: str | None = Field(default=None, pattern="^(approve|reject|flag)$")
    reason: str | None = Field(default=None, max_length=2000)


class CompareRequest(BaseModel):
    source_document_id: uuid.UUID
    target_document_id: uuid.UUID
    source_invoice_id: uuid.UUID | None = None
    target_invoice_id: uuid.UUID | None = None


class ComparisonReviewRequest(BaseModel):
    action: str = Field(pattern="^(approve|reject|flag)$")
    reason: str | None = None


TokenResponse.model_rebuild()
