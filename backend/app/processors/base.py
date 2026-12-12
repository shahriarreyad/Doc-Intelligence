"""Shared result types for all processors."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ProcessingError(Exception):
    """A document could not be processed (corrupt, unreadable, unsupported)."""


@dataclass
class PageResult:
    page_number: int  # 1-based
    text: str
    source: str  # digital | ocr:<engine> | spreadsheet | csv | none
    ocr_confidence: float | None = None
    sheet_name: str | None = None
    tables: list[list[list[str]]] = field(default_factory=list)
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def char_count(self) -> int:
        return len(self.text or "")


@dataclass
class TableSheet:
    """A parsed spreadsheet sheet / CSV table (header + rows as raw values)."""

    name: str
    header: list[str]
    rows: list[list[Any]]
    hidden: bool = False
    formulas: dict[str, str] = field(default_factory=dict)  # cell -> formula text
    key_values: dict[str, Any] = field(default_factory=dict)  # "Label: value" pairs above the table


@dataclass
class ProcessedDocument:
    file_type: str
    page_count: int
    pages: list[PageResult]
    is_scanned: bool = False
    sheets: list[TableSheet] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return "\n\n".join(f"--- page {p.page_number} ---\n{p.text}" for p in self.pages if p.text)
