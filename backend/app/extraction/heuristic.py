"""Deterministic rule-based extractor (no LLM).

This is the offline fallback and the default when no LLM credentials are
configured. It is intentionally conservative: when a label is not found the
field is left null rather than guessed. Its results are always labelled
``heuristic-rules`` so they are never mistaken for LLM output.
"""
from __future__ import annotations

import re
from decimal import Decimal

from app.extraction.normalization import detect_currency, parse_date, to_decimal
from app.extraction.schemas import RawExtraction, RawField, RawLineItem

HEURISTIC_VERSION = "heuristic-rules-v1.2"

AMOUNT_TOKEN = re.compile(r"(?<![\w.])[-(]?(?:[A-Z]{3}\s?|[$€£₹]\s?|RM\s?)?\d{1,3}(?:[,.' ]\d{3})*(?:[.,]\d{1,2})?\)?(?![\w])|(?<![\w.])\d+[.,]\d{2}(?![\w])")
PERCENT = re.compile(r"(\d{1,2}(?:[.,]\d{1,3})?)\s*%")

INVOICE_NO = [
    re.compile(r"\b(?:invoice|inv|bill|receipt|document|doc|reference|ref)\.?\s*(?:(?:no|number|num|nbr|id)\b\.?|#)\s*[:#.\-]?\s*([$A-Z0-9][A-Z0-9\-/_.]{1,30})", re.I),
    re.compile(r"\binvoice\s*[:#]\s*([A-Z0-9][A-Z0-9\-/_.]{1,30})", re.I),
    re.compile(r"(?<![A-Z])#\s?([A-Z0-9][A-Z0-9\-/_.]{2,30})", re.I),
]
DATE_LABEL = re.compile(r"\b(invoice\s*date|date\s*of\s*issue|issue\s*date|issued|bill\s*date|date|dated|tarikh)\b\s*[:.\-]?\s*(.*)", re.I)
DUE_LABEL = re.compile(r"\b(due|payment)\s*(date|by)\b", re.I)
SUPPLIER_LABEL = re.compile(r"^\s*(from|supplier|seller|vendor|issued\s*by|company|sold\s*by|merchant|biller)\s*[:\-]\s*(.*)$", re.I)
CUSTOMER_LABEL = re.compile(r"^\s*(bill(?:ed)?\s*to|sold\s*to|customer(?:\s*name)?|client|buyer|invoice\s*to|recipient|to)\s*[:\-]?\s*(.*)$", re.I)

MONEY_LABELS: dict[str, list[tuple[re.Pattern[str], int]]] = {
    "subtotal": [(re.compile(r"\b(sub[\s\-]?total|net\s*(amount|total)|total\s*(excl|before\s*tax|net)|amount\s*before\s*tax|total\s*excluding)", re.I), 3)],
    "discount": [(re.compile(r"\b(discount|rebate|less)\b", re.I), 3)],
    "shipping": [(re.compile(r"\b(shipping|freight|delivery|postage|handling)\b", re.I), 3)],
    "tax": [
        (re.compile(r"\b(total\s*tax|tax\s*amount|vat\s*amount|gst\s*amount|sales\s*tax)\b", re.I), 4),
        (re.compile(r"\b(tax|vat|gst|sst)\b", re.I), 3),
    ],
    "total": [
        (re.compile(r"\b(grand\s*total)\b", re.I), 6),
        (re.compile(r"\b(total\s*(amount\s*)?due|amount\s*due|balance\s*due|total\s*payable|amount\s*payable|invoice\s*total)\b", re.I), 5),
        (re.compile(r"\btotal\s*(incl|inclusive|including|rounded)", re.I), 4),
        (re.compile(r"\b(total(\s*amount)?|total\s*\(?[A-Z]{3}\)?)\b", re.I), 2),
    ],
}
TAX_EXCLUDE = re.compile(r"\b(tax\s*(id|no|number|reg|invoice|registration)|gst\s*(reg|id|no)|vat\s*(no|reg|id|number)|incl\.?\s*(of)?\s*(tax|gst|vat)|excl)", re.I)
TOTAL_EXCLUDE = re.compile(r"\b(sub[\s\-]?total|total\s*(qty|quantity|items?|units|tax|discount|excl)|net\s*total|total\s*before)", re.I)
SUBTOTAL_EXCLUDE = re.compile(r"\bdiscount\b", re.I)
HEADER_HINT = re.compile(r"\b(description|item|product|service|particulars)\b", re.I)
QTY_HINT = re.compile(r"\b(qty|quantity|units|hrs|hours)\b", re.I)
# street / postal lines are part of an address block, never a company name
ADDRESS_LIKE = re.compile(
    r"^\s*(\d+[\w/\-]*,?\s+.*\b(road|rd|street|st|avenue|ave|lane|ln|row|way|drive|dr|blvd|boulevard|court|ct|place|pl|square|sq|"
    r"park|close|crescent|parade|highway|hwy|jalan|jln|strasse|straße|str|weg|platz|gasse|rue|via|calle)\b"
    r"|(p\.?\s?o\.?\s*box|suite|unit|floor|level)\b)",
    re.I,
)
KEY_VALUE_LINE = re.compile(r"^\s*[A-Za-z][A-Za-z .#/]{1,24}:\s*\S")
SKIP_PARTY = re.compile(r"^(tax\s+)?(invoice|receipt|bill|statement|credit\s*note|page\s*\d+|date|original|copy|tel|phone|fax|email|www\.|http)", re.I)


def _amounts(line: str) -> list[str]:
    tokens = []
    for m in AMOUNT_TOKEN.finditer(line):
        tok = m.group(0).strip()
        # skip percentages and bare years/ids
        end = m.end()
        if end < len(line) and line[end:end + 1] == "%":
            continue
        if re.fullmatch(r"\d{4,}", tok) and not re.search(r"[.,]", tok):
            continue
        tokens.append(tok)
    return tokens


def _field(value: str | None, evidence: str | None, page: int | None, conf: float) -> RawField:
    if value is None:
        return RawField()
    return RawField(value=value.strip(), evidence=(evidence or value).strip()[:200], page=page, confidence=conf)


LEGAL_SUFFIX = re.compile(r"\b(ltd|limited|inc|llc|llp|plc|gmbh|ag|co|corp|corporation|company|pte|pvt|sdn\s+bhd|bhd|s\.?a\.?|b\.?v\.?|studio|partners|group|services)\b\.?", re.I)
TITLE_SUFFIX = re.compile(r"\s+(?:tax\s+)?(?:invoice|receipt|bill|statement|credit\s+note)\s*$", re.I)


def _clean_name(text: str) -> str | None:
    text = re.split(r"\s{3,}|\t|\|", text.strip())[0]
    text = TITLE_SUFFIX.sub("", text)  # right-aligned document title merged by OCR
    text = re.sub(r"^[^A-Za-z0-9(]+", "", text)  # leading OCR junk
    text = re.sub(r"\s+(invoice|date|no\.?|number)\s*[:#].*$", "", text, flags=re.I)
    text = text.strip(" :,-")
    if len(text) < 2 or not re.search(r"[A-Za-z]", text):
        return None
    return text[:200]


class HeuristicExtractor:
    name = "heuristic-rules"
    version = HEURISTIC_VERSION

    def extract(self, pages: list[tuple[int, str]]) -> RawExtraction:
        lines: list[tuple[int, str]] = []
        for page_no, text in pages:
            for raw in (text or "").splitlines():
                line = raw.strip()
                if line:
                    lines.append((page_no, line))
        full_text = "\n".join(ln for _, ln in lines)
        out = RawExtraction(document_type=self._doc_type(full_text))

        out.invoice_number = self._invoice_number(lines)
        out.invoice_date = self._date(lines)
        out.supplier_name = self._supplier(lines)
        out.customer_name = self._customer(lines)

        cur, cur_ev = detect_currency(full_text)
        if cur:
            out.currency = RawField(value=cur, evidence=cur_ev, confidence=0.7)

        money = self._money(lines)
        for key, value in money.items():
            setattr(out, key, value)
        out.line_items = self._line_items(lines)
        if not lines:
            out.warnings.append("No text available for extraction")
        return out

    # ------------------------------------------------------------------ fields
    @staticmethod
    def _doc_type(text: str) -> str:
        head = text[:3000].lower()
        if "credit note" in head:
            return "credit_note"
        if "invoice" in head:
            return "invoice"
        if "receipt" in head or "cashier" in head or "change" in head:
            return "receipt"
        return "other"

    @staticmethod
    def _invoice_number(lines: list[tuple[int, str]]) -> RawField:
        for pattern_idx, pattern in enumerate(INVOICE_NO):
            for page, line in lines:
                if pattern_idx == 0 and DATE_LABEL.search(line) and not re.search(r"(no|number|#)", line, re.I):
                    continue
                m = pattern.search(line)
                if m:
                    value = m.group(1).rstrip(".-/")
                    if value.startswith("$"):  # common OCR confusion S -> $ inside identifiers
                        value = "S" + value[1:]
                    if re.search(r"\d", value) and not parse_date(value).value or re.fullmatch(r"[A-Z]{2,}\d+", value):
                        return _field(value, line, page, 0.75 if pattern_idx < 2 else 0.4)
        # label on its own line, value on the next
        for i, (page, line) in enumerate(lines[:-1]):
            if re.fullmatch(r"(invoice|inv|receipt)\s*(no|number|#)\.?\s*[:#]?", line, re.I):
                nxt = lines[i + 1][1].split()[0]
                if re.search(r"\d", nxt):
                    return _field(nxt, f"{line} {lines[i + 1][1]}", page, 0.6)
        return RawField()

    @staticmethod
    def _date(lines: list[tuple[int, str]]) -> RawField:
        for i, (page, line) in enumerate(lines):
            if DUE_LABEL.search(line):
                continue
            m = DATE_LABEL.search(line)
            if m:
                rest = m.group(2) or (lines[i + 1][1] if i + 1 < len(lines) else "")
                parsed = parse_date(rest)
                if parsed.value and parsed.raw:
                    return _field(parsed.raw, line, page, 0.7 if not parsed.ambiguous else 0.45)
        for page, line in lines[:60]:
            if DUE_LABEL.search(line):
                continue
            parsed = parse_date(line)
            if parsed.value and parsed.raw:
                return _field(parsed.raw, line, page, 0.4)
        return RawField()

    @staticmethod
    def _supplier(lines: list[tuple[int, str]]) -> RawField:
        for i, (page, line) in enumerate(lines):
            m = SUPPLIER_LABEL.match(line)
            if m:
                value = _clean_name(m.group(2)) or (_clean_name(lines[i + 1][1]) if i + 1 < len(lines) else None)
                if value:
                    return _field(value, line, page, 0.7)
        # fallback: letterhead. Stop at the customer block; skip titles, labels, dates and address lines.
        candidates: list[tuple[int, str, str]] = []
        for page, line in lines[:10]:
            if CUSTOMER_LABEL.match(line):
                break
            if SKIP_PARTY.match(line) or KEY_VALUE_LINE.match(line) or ADDRESS_LIKE.match(line) or parse_date(line).value:
                continue
            if INVOICE_NO[0].search(line):
                continue
            if _amounts(line) and not re.search(r"[A-Za-z]{3,}", line):
                continue
            name = _clean_name(line)
            if name and len(name) >= 3:
                candidates.append((page, line, name))
        # a legal-entity suffix (Ltd, GmbH, Sdn Bhd ...) is real evidence of a company name: prefer that line
        for page, line, name in candidates:
            if LEGAL_SUFFIX.search(name):
                return _field(name, line, page, 0.55)
        if candidates:
            page, line, name = candidates[0]
            return _field(name, line, page, 0.35)
        return RawField()

    @staticmethod
    def _customer(lines: list[tuple[int, str]]) -> RawField:
        for i, (page, line) in enumerate(lines):
            m = CUSTOMER_LABEL.match(line)
            if not m:
                continue
            if m.group(1).lower() == "to" and not m.group(2):
                continue
            value = _clean_name(m.group(2)) if m.group(2) else None
            if not value and i + 1 < len(lines):
                value = _clean_name(lines[i + 1][1])
            if value:
                return _field(value, line, page, 0.65)
        return RawField()

    @staticmethod
    def _money(lines: list[tuple[int, str]]) -> dict[str, RawField]:
        candidates: dict[str, list[tuple[int, int, RawField]]] = {}  # key -> [(priority, line_index, field)]
        for idx, (page, line) in enumerate(lines):
            for key, patterns in MONEY_LABELS.items():
                for pattern, priority in patterns:
                    m = pattern.search(line)
                    if not m:
                        continue
                    # labels sit at the start of a line ("Total due: 10.00"); a label inside running prose
                    # ("... report a total of 1,000,000") is not a financial field
                    words_before = len(re.findall(r"[A-Za-z]{2,}", line[: m.start()]))
                    if words_before > 2:
                        continue
                    if key in ("discount", "shipping") and (words_before > 0 or len(_amounts(line)) >= 3):
                        # generic words ("delivery", "less") also appear in item descriptions
                        continue
                    if key == "tax" and TAX_EXCLUDE.search(line):
                        continue
                    if key == "total" and TOTAL_EXCLUDE.search(line):
                        continue
                    if key == "subtotal" and SUBTOTAL_EXCLUDE.search(line):
                        continue
                    label_end = m.end()
                    if len(re.findall(r"[A-Za-z]{2,}", line[label_end:])) > 4:
                        continue
                    amounts = _amounts(line[label_end:])
                    evidence = line
                    if not amounts and idx + 1 < len(lines) and not any(
                        p.search(lines[idx + 1][1]) for ps in MONEY_LABELS.values() for p, _ in ps
                    ):
                        amounts = _amounts(lines[idx + 1][1])
                        evidence = f"{line} {lines[idx + 1][1]}"
                    if not amounts:
                        continue
                    value = amounts[-1]
                    if to_decimal(value) is None:
                        continue
                    candidates.setdefault(key, []).append((priority, idx, _field(value, evidence, page, 0.7 if priority >= 3 else 0.55)))
                    break
        best: dict[str, tuple[int, int, RawField]] = {}
        # total: highest priority; for equal priority the later line wins (totals sit at the bottom)
        if "total" in candidates:
            best["total"] = max(candidates["total"], key=lambda c: (c[0], c[1]))
        anchor = best["total"][1] if "total" in best else None
        for key, cands in candidates.items():
            if key == "total":
                continue
            if anchor is None:
                best[key] = max(cands, key=lambda c: (c[0], c[1]))
            else:
                # the summary block lives next to the total: prefer the candidate closest to it
                best[key] = max(cands, key=lambda c: (c[0], -abs(c[1] - anchor)))
        result = {k: v[2] for k, v in best.items()}
        # tax rate: only when a percentage is printed on the tax line
        if "tax" in result and result["tax"].evidence:
            pm = PERCENT.search(result["tax"].evidence)
            if pm:
                result["tax_rate"] = _field(pm.group(1), result["tax"].evidence, result["tax"].page, 0.7)
        # a discount printed as positive is still a reduction; keep sign as printed
        return result

    @staticmethod
    def _line_items(lines: list[tuple[int, str]]) -> list[RawLineItem]:
        items: list[RawLineItem] = []
        header_idx = None
        for idx, (_, line) in enumerate(lines):
            if HEADER_HINT.search(line) and (QTY_HINT.search(line) or re.search(r"\b(amount|price|total)\b", line, re.I)):
                header_idx = idx
                break
        start = header_idx + 1 if header_idx is not None else 0
        def row_re(num: str) -> re.Pattern[str]:
            return re.compile(
                r"^(?:\d{1,3}[.)]?\s+)?(?P<desc>.*?[A-Za-z].*?)\s+(?P<qty>\d+(?:[.,]\d{1,3})?)\s*(?:x|@|pcs|units?|hrs?)?\s+"
                rf"(?P<price>[$€£]?\s?{num})\s+(?:(?P<tax>\d{{1,2}}(?:\.\d+)?%)\s+)?(?P<amt>[$€£]?\s?-?{num})\s*$",
                re.I,
            )

        # "1 196.97" can be a space-grouped thousand or a quantity followed by a price. Try the reading
        # without space grouping first and keep whichever reading is arithmetically consistent.
        strict = row_re(r"\d[\d,.']*[.,]\d{2}")
        loose = row_re(r"[\d,.' ]*\d[.,]\d{2}")

        def consistent(m: re.Match[str]) -> bool:
            q, pr, a = to_decimal(m.group("qty")), to_decimal(m.group("price")), to_decimal(m.group("amt"))
            return q is not None and pr is not None and a is not None and abs(q * pr - a) <= Decimal("0.05")

        for page, line in lines[start:]:
            if any(p.search(line) for key in ("subtotal", "total") for p, _ in MONEY_LABELS[key]) and header_idx is not None:
                break
            matches = [m for m in (strict.match(line), loose.match(line)) if m]
            if not matches:
                continue
            m = next((x for x in matches if consistent(x)), matches[0])
            if header_idx is None and not consistent(m):
                # without a table header only accept rows whose arithmetic is self-consistent
                continue
            items.append(
                RawLineItem(
                    description=m.group("desc").strip(" -|"),
                    quantity=m.group("qty"),
                    unit_price=m.group("price").strip(),
                    amount=m.group("amt").strip(),
                    page=page,
                    evidence=line[:200],
                )
            )
        return items
