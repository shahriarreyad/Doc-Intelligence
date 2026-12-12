"""Pydantic schemas for extraction.

``RawExtraction`` is what an extractor (LLM or heuristic) must return; it is
validated strictly. ``NormalizedInvoice`` is the typed, Decimal-based result
after deterministic normalisation and grounding checks.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCALAR_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    "subtotal",
    "tax",
    "tax_rate",
    "discount",
    "shipping",
    "other_charges",
    "total",
)
REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "total")
MONEY_FIELDS = ("subtotal", "tax", "discount", "shipping", "other_charges", "total")


class RawField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = None
    evidence: str | None = Field(default=None, description="Verbatim text from the document supporting the value")
    page: int | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("value", "evidence", mode="before")
    @classmethod
    def _coerce(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, int | float):
            return str(v)
        if isinstance(v, str) and v.strip().lower() in ("", "null", "none", "n/a", "unknown"):
            return None
        return v


class RawLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    quantity: str | None = None
    unit_price: str | None = None
    amount: str | None = None
    tax: str | None = None
    page: int | None = None
    evidence: str | None = None

    @field_validator("description", "quantity", "unit_price", "amount", "tax", "evidence", mode="before")
    @classmethod
    def _coerce(cls, v: Any) -> Any:
        if isinstance(v, int | float):
            return str(v)
        return v


class RawExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: Literal["invoice", "receipt", "credit_note", "statement", "other"] = "other"
    invoice_number: RawField = Field(default_factory=RawField)
    invoice_date: RawField = Field(default_factory=RawField)
    supplier_name: RawField = Field(default_factory=RawField)
    customer_name: RawField = Field(default_factory=RawField)
    currency: RawField = Field(default_factory=RawField)
    subtotal: RawField = Field(default_factory=RawField)
    tax: RawField = Field(default_factory=RawField)
    tax_rate: RawField = Field(default_factory=RawField)
    discount: RawField = Field(default_factory=RawField)
    shipping: RawField = Field(default_factory=RawField)
    other_charges: RawField = Field(default_factory=RawField)
    total: RawField = Field(default_factory=RawField)
    line_items: list[RawLineItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class NormalizedLineItem(BaseModel):
    position: int
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    tax: Decimal | None = None
    source_page: int | None = None
    evidence: str | None = None


class NormalizedInvoice(BaseModel):
    record_index: int = 0
    document_type: str = "other"
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    tax_rate: Decimal | None = None
    discount: Decimal | None = None
    shipping: Decimal | None = None
    other_charges: Decimal | None = None
    total: Decimal | None = None
    line_items: list[NormalizedLineItem] = Field(default_factory=list)
    field_evidence: dict[str, dict[str, Any]] = Field(default_factory=dict)
    field_confidence: dict[str, float] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    ungrounded_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    # hybrid mode: fields where the deterministic and LLM readings disagree
    conflicts: dict[str, dict[str, Any]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ExtractionOutcome(BaseModel):
    invoices: list[NormalizedInvoice]
    method: str  # e.g. "llm:openai", "heuristic-rules", "spreadsheet-rules"
    model_name: str | None = None
    prompt_version: str | None = None
    extraction_version: str
    usage: dict[str, Any] | None = None
    raw: list[dict[str, Any]] = Field(default_factory=list)
    pages_used: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
