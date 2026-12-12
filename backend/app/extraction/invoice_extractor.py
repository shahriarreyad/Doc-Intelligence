"""Extraction orchestrator.

1. Spreadsheets -> deterministic structural extraction.
2. Text documents -> select the most relevant pages (bounded by
   ``LLM_MAX_PAGES_FOR_EXTRACTION`` and ``LLM_MAX_INPUT_CHARS``; a 1,000-page
   PDF is never sent whole) -> LLM provider (or heuristic extractor).
3. Normalise every value deterministically (Decimal, ISO dates, ISO currency).
4. Grounding check: every extracted value must be traceable to the source
   text. Values that cannot be found are kept but flagged as *ungrounded* and
   force human review - an AI guess never becomes a verified fact.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal

from rapidfuzz import fuzz

from app.core.config import get_settings
from app.extraction.heuristic import HEURISTIC_VERSION, HeuristicExtractor
from app.extraction.llm_provider import LLMError, get_llm_provider
from app.extraction.normalization import (
    amount_variants,
    detect_currency,
    normalize_currency,
    normalize_invoice_number,
    normalize_party_name,
    parse_date,
    to_decimal,
)
from app.extraction.prompts import PROMPT_VERSION, build_user_prompt
from app.extraction.schemas import (
    MONEY_FIELDS,
    REQUIRED_FIELDS,
    ExtractionOutcome,
    NormalizedInvoice,
    NormalizedLineItem,
    RawExtraction,
)
from app.extraction.spreadsheet_extractor import SPREADSHEET_VERSION, extract_from_sheets
from app.processors.base import ProcessedDocument

log = logging.getLogger(__name__)

EXTRACTION_VERSION = "1.3.0"
_KEYWORDS = re.compile(r"\b(invoice|total|subtotal|tax|vat|gst|amount|qty|quantity|bill to|due|receipt|balance)\b", re.I)


# --------------------------------------------------------------------------- page selection
def select_relevant_pages(pages: list[tuple[int, str]], max_pages: int, max_chars: int) -> tuple[list[tuple[int, str]], bool]:
    """Pick the pages most likely to hold invoice header/totals. Always keeps first and last page."""
    non_empty = [(n, t) for n, t in pages if t and t.strip()]
    if not non_empty:
        return [], False
    if len(non_empty) <= max_pages and sum(len(t) for _, t in non_empty) <= max_chars:
        return non_empty, False
    scores = {n: len(_KEYWORDS.findall(t)) + (5 if re.search(r"invoice\s*(no|number|#)", t, re.I) else 0)
              for n, t in non_empty}
    keep = {non_empty[0][0], non_empty[-1][0]}
    for n, _ in sorted(non_empty, key=lambda p: -scores[p[0]]):
        if len(keep) >= max_pages:
            break
        keep.add(n)
    chosen = [(n, t) for n, t in non_empty if n in keep]
    budget = max_chars
    trimmed: list[tuple[int, str]] = []
    for n, t in chosen:
        if budget <= 0:
            break
        trimmed.append((n, t[:budget]))
        budget -= len(t)
    return trimmed, True


def format_pages(pages: list[tuple[int, str]]) -> str:
    return "\n\n".join(f"[page {n}]\n{t}" for n, t in pages)


# --------------------------------------------------------------------------- grounding
def _norm_text(text: str) -> str:
    return " ".join(text.lower().split())


def _grounded(field: str, value: object, evidence: str | None, source_norm: str, source_alnum: str) -> bool:
    if value is None:
        return True
    if field in MONEY_FIELDS or field == "tax_rate":
        dec = value if isinstance(value, Decimal) else to_decimal(value)
        if dec is None:
            return False
        variants = amount_variants(dec) if field != "tax_rate" else {f"{dec.normalize():f}", f"{dec:.1f}", f"{dec:.2f}"}
        return any(v.lower() in source_norm for v in variants)
    if field == "invoice_number":
        key = re.sub(r"[^a-z0-9]", "", str(value).lower())
        return bool(key) and key in source_alnum
    if field == "invoice_date":
        if evidence and _norm_text(evidence) in source_norm:
            return True
        d = value
        forms = {d.isoformat(), d.strftime("%d/%m/%Y"), d.strftime("%m/%d/%Y"), d.strftime("%d.%m.%Y"),  # type: ignore[union-attr]
                 d.strftime("%d %b %Y").lower(), d.strftime("%b %d, %Y").lower(), d.strftime("%d-%m-%Y")}  # type: ignore[union-attr]
        return any(f.lower() in source_norm for f in forms)
    if field == "currency":
        return str(value).lower() in source_norm or bool(evidence and _norm_text(evidence) in source_norm)
    # names: fuzzy containment tolerates OCR noise
    return fuzz.partial_ratio(_norm_text(str(value)), source_norm) >= 85


# --------------------------------------------------------------------------- normalisation
def normalize_raw(raw: RawExtraction, source_text: str, record_index: int = 0) -> NormalizedInvoice:
    inv = NormalizedInvoice(record_index=record_index, document_type=raw.document_type)
    source_norm = _norm_text(source_text)
    source_alnum = re.sub(r"[^a-z0-9]", "", source_text.lower())

    def record(name: str, value: object, raw_field) -> None:  # noqa: ANN001
        setattr(inv, name, value)
        if value is None:
            return
        inv.field_evidence[name] = {"text": raw_field.evidence, "page": raw_field.page, "raw": raw_field.value}
        if raw_field.confidence is not None:
            inv.field_confidence[name] = round(float(raw_field.confidence), 3)

    record("invoice_number", normalize_invoice_number(raw.invoice_number.value), raw.invoice_number)
    pd = parse_date(raw.invoice_date.value)
    if raw.invoice_date.value and pd.value is None:
        inv.warnings.append(f"Unparseable invoice date '{raw.invoice_date.value}'")
    if pd.ambiguous:
        inv.ambiguous_fields.append("invoice_date")
    record("invoice_date", pd.value, raw.invoice_date)
    record("supplier_name", normalize_party_name(raw.supplier_name.value), raw.supplier_name)
    record("customer_name", normalize_party_name(raw.customer_name.value), raw.customer_name)

    currency = normalize_currency(raw.currency.value)
    if raw.currency.value and currency is None:
        inv.warnings.append(f"Currency '{raw.currency.value}' is not an unambiguous ISO code; left empty")
    record("currency", currency, raw.currency)

    for name in (*MONEY_FIELDS, "tax_rate"):
        raw_field = getattr(raw, name)
        dec = to_decimal(raw_field.value)
        if raw_field.value and dec is None:
            inv.warnings.append(f"Unparseable amount for {name}: '{raw_field.value}'")
        if name == "discount" and dec is not None:
            dec = abs(dec)  # discounts are stored as positive reductions
        record(name, dec, raw_field)

    for pos, li in enumerate(raw.line_items, start=1):
        inv.line_items.append(
            NormalizedLineItem(
                position=pos,
                description=(li.description or "").strip() or None,
                quantity=to_decimal(li.quantity),
                unit_price=to_decimal(li.unit_price),
                amount=to_decimal(li.amount),
                tax=to_decimal(li.tax),
                source_page=li.page,
                evidence=li.evidence,
            )
        )

    inv.missing_fields = [f for f in REQUIRED_FIELDS if getattr(inv, f) is None]
    for name in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency", *MONEY_FIELDS, "tax_rate"):
        value = getattr(inv, name)
        ev = inv.field_evidence.get(name, {}).get("text")
        if value is not None and not _grounded(name, value, ev, source_norm, source_alnum):
            inv.ungrounded_fields.append(name)
            inv.field_confidence[name] = min(inv.field_confidence.get(name, 0.5), 0.2)
    inv.warnings.extend(raw.warnings)
    return inv


# --------------------------------------------------------------------------- orchestrator
class InvoiceExtractor:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.heuristic = HeuristicExtractor()

    def extract(self, processed: ProcessedDocument) -> ExtractionOutcome:
        if processed.sheets:
            return self._extract_spreadsheet(processed)
        return self._extract_text(processed)

    def _extract_spreadsheet(self, processed: ProcessedDocument) -> ExtractionOutcome:
        pages = {p.sheet_name: p.page_number for p in processed.pages if p.sheet_name}
        raws = extract_from_sheets(processed.sheets, sheet_pages=pages)
        source = "\n".join(p.text for p in processed.pages)
        warnings: list[str] = []
        if not raws:
            warnings.append("No invoice fields recognised in spreadsheet headers; falling back to text rules")
            raw = self.heuristic.extract([(p.page_number, p.text) for p in processed.pages])
            raws = [raw]
            method = "heuristic-rules"
        else:
            method = "spreadsheet-rules"
        invoices = [normalize_raw(r, source, i) for i, r in enumerate(raws)]
        return ExtractionOutcome(
            invoices=invoices,
            method=method,
            extraction_version=f"{EXTRACTION_VERSION}+{SPREADSHEET_VERSION}",
            raw=[r.model_dump() for r in raws],
            pages_used=[p.page_number for p in processed.pages],
            warnings=warnings,
        )

    def _extract_text(self, processed: ProcessedDocument) -> ExtractionOutcome:
        s = self.settings
        all_pages = [(p.page_number, p.text) for p in processed.pages]
        selected, truncated = select_relevant_pages(all_pages, s.llm_max_pages_for_extraction, s.llm_max_input_chars)
        source = "\n".join(t for _, t in all_pages)
        warnings: list[str] = []
        if truncated:
            warnings.append(f"Extraction used {len(selected)} of {len(all_pages)} pages (relevance-selected)")

        provider = None
        try:
            provider = get_llm_provider()
        except LLMError as exc:
            warnings.append(f"LLM provider unavailable: {exc}")
            if not s.llm_fallback_to_heuristic:
                raise

        if provider is not None and selected:
            try:
                prompt = build_user_prompt(format_pages(selected), [n for n, _ in selected], truncated)
                result = provider.extract(prompt)
                inv = normalize_raw(result.data, source)
                return ExtractionOutcome(
                    invoices=[inv],
                    method=f"llm:{result.provider}",
                    model_name=result.model,
                    prompt_version=PROMPT_VERSION,
                    extraction_version=EXTRACTION_VERSION,
                    usage=result.usage,
                    raw=[result.data.model_dump()],
                    pages_used=[n for n, _ in selected],
                    warnings=warnings,
                )
            except LLMError as exc:
                log.warning("LLM extraction failed (%s): %s", type(exc).__name__, exc)
                warnings.append(f"LLM extraction failed ({type(exc).__name__}): {exc}")
                if not s.llm_fallback_to_heuristic:
                    raise

        raw = self.heuristic.extract(selected or all_pages)
        inv = normalize_raw(raw, source)
        if provider is not None:
            inv.warnings.append("Heuristic fallback used after LLM failure")
        # heuristic currency fallback: explicit evidence anywhere in the document
        if inv.currency is None:
            cur, ev = detect_currency(source)
            if cur:
                inv.currency = cur
                inv.field_evidence["currency"] = {"text": ev, "page": None, "raw": ev}
        return ExtractionOutcome(
            invoices=[inv],
            method="heuristic-rules" if provider is None else "heuristic-rules(fallback)",
            extraction_version=f"{EXTRACTION_VERSION}+{HEURISTIC_VERSION}",
            raw=[raw.model_dump()],
            pages_used=[n for n, _ in (selected or all_pages)],
            warnings=warnings,
        )
