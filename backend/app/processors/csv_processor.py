"""CSV parsing with encoding detection and delimiter sniffing."""
from __future__ import annotations

import csv
import io
import logging

from app.processors.base import PageResult, ProcessedDocument, ProcessingError
from app.processors.excel_processor import sheet_to_text, split_sheet

ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")


def decode_bytes(data: bytes) -> tuple[str, str]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    for enc in ENCODINGS[:2]:
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(data[:200_000]).best()
        if best is not None and best.encoding:
            return data.decode(best.encoding, errors="replace"), best.encoding
    except Exception as exc:  # charset detection is best effort
        logging.getLogger(__name__).debug("charset detection failed: %s", exc)
    return data.decode("cp1252", errors="replace"), "cp1252"


def sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        return max(counts, key=counts.get) if any(counts.values()) else ","


def process_csv(data: bytes) -> ProcessedDocument:
    text, encoding = decode_bytes(data)
    if not text.strip():
        raise ProcessingError("CSV file is empty")
    delimiter = sniff_delimiter(text[:20_000])
    try:
        grid = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    except csv.Error as exc:
        raise ProcessingError(f"Malformed CSV: {exc}") from exc
    grid = [[c.strip() if c.strip() else None for c in row] for row in grid]
    sheet = split_sheet(grid, "csv")
    page = PageResult(1, sheet_to_text(sheet), "csv", sheet_name="csv",
                      metadata={"rows": len(sheet.rows), "columns": len(sheet.header)})
    return ProcessedDocument(
        file_type="csv",
        page_count=1,
        pages=[page],
        sheets=[sheet],
        metadata={"encoding": encoding, "delimiter": delimiter},
    )
