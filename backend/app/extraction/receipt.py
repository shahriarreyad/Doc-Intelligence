"""Receipt-aware deterministic extraction.

Retail receipts differ from invoices: no invoice number, the merchant name is a
letterhead line near registration numbers, totals come in several flavours
(total, rounded total, total incl. tax, cash, change) and line items are short
rows with right-aligned amounts that often use thousands separators
("60.000").

Instead of "first regex wins", every field is chosen by **scoring candidates**
with explicit, inspectable features:

* label strength and exclusions on the same line (``TOTAL`` vs ``SUBTOTAL`` /
  ``TOTAL QTY`` / ``ROUNDING ADJ`` / ``... INCLUDES GST``),
* position of the amount relative to the label (first amount after the label,
  not simply the last number on the line),
* cross-field consistency (subtotal + tax = total, cash - change = total, an
  amount repeated on the payment line),
* vertical position on the page.

When the best two candidates are close, the value is kept but its confidence is
lowered and a warning names the alternatives, so the record goes to review
instead of silently picking one (uncertainty is preserved, never hidden).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.extraction.normalization import parse_date, to_decimal
from app.extraction.schemas import RawExtraction, RawField, RawLineItem

RECEIPT_VERSION = "receipt-rules-v1.0"

# amounts: grouped thousands (60.000 / 1,234.50), plain decimals (9.00), optional currency prefix
AMOUNT = re.compile(
    r"(?<![\w.,/:])(?:RM|Rp\.?|S\$|\$|USD|IDR|MYR|SGD)?\s?-?"
    r"(?:\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{1,2})(?![\w]|[.,]\d)",
    re.I,
)
PLAIN_INT = re.compile(r"(?<![\w.,/:-])\d{3,7}(?![\w.,/:])")
PERCENT = re.compile(r"\d{1,2}(?:[.,]\d+)?\s*%")

TOTAL_LABELS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"grand\s*total", re.I), 6.0),
    (re.compile(r"total\s*(amount\s*)?(due|payable)|amount\s*due|balance\s*due|nett?\s*total|total\s*nett?|total\s*bayar|jumlah", re.I), 5.0),
    (re.compile(r"total\s*(incl|inclusive|including|rounded|after|round)|round(ed|ing)?\s*total|total\s*sales", re.I), 5.0),
    (re.compile(r"total\s*(\(?rm\)?|amount|amt|rp|price)\b|\btotal\s*:", re.I), 4.5),
    (re.compile(r"\btotal\b|\bttl\b|\b[it]otai\b|\bt0tal\b|\biotal\b|\btota[l1]\b", re.I), 3.5),
]
TOTAL_EXCLUDE = re.compile(
    r"sub\s*-?\s*total|total\s*(qty|quantity|items?|item\(s\)|disc|discount|saving|savings|tax|gst|vat|ppn|excl|exclusive|before|"
    r"weight|points?|pts|tender|paid\s*by)|includes?\b.*\b(gst|tax|vat|ppn)|gst\s*summary|round(ing)?\s*adj|"
    r"\bexcl(uding|usive|\.)?\b|\b(tax|gst|vat|ppn)\s*total|"
    r"\bchange\b|\bkembali\b|cash\s*back|\bqty\b|no\.?\s*of\s*items?|item\s*count",
    re.I,
)
SUBTOTAL_LABEL = re.compile(r"sub\s*-?\s*total|total\s*(excl|exclusive|before)|net\s*amount|amount\s*before|total\s*sales\s*\(excl", re.I)
TAX_LABEL = re.compile(r"\b(gst|vat|tax|ppn|pb1|sst|service\s*tax|pajak)\b", re.I)
TAX_EXCLUDE = re.compile(r"gst\s*(id|reg|no|number|summary)|tax\s*(invoice|code|id)|reg\.?\s*no|\bid\b\s*[:#]|npwp|tax\s*excl", re.I)
DISCOUNT_LABEL = re.compile(r"^\W*(discount|disc\b|diskon|potongan|savings?|promo|voucher)", re.I)
SERVICE_LABEL = re.compile(r"\bservice\b(?!\s*tax)|\bsvc\b|\bsc\b\s", re.I)
PAYMENT_LABEL = re.compile(r"\b(cash|tunai|visa|master(card)?|debit|credit|card|amex|e-?wallet|gopay|ovo|tendered|paid|payment|bayar)\b", re.I)
CHANGE_LABEL = re.compile(r"\b(change|kembali(an)?|balance\s*returned)\b", re.I)
NON_ITEM = re.compile(
    r"total|sub\s*total|\btax\b|\bgst\b|\bsst\b|\bvat\b|ppn|pb1|service|cash|change|kembali|tunai|card|visa|master|debit|credit|"
    r"round|disc|diskon|saving|tender|balance|payment|bayar|qty\s*:|items?\s*:|change|thank|terima|kasih|member|point",
    re.I,
)
DATE_PATTERNS = [
    re.compile(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-](?:\d{4}|\d{2})\b"),
    re.compile(r"\b\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2}\b"),
    re.compile(r"\b\d{1,2}\s*[-/ ]?\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*[-/ ]?\s*(?:\d{4}|\d{2})\b", re.I),
    re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\b", re.I),
]
DATE_LABEL = re.compile(r"\b(date|tarikh|tanggal|tgl|dated)\b", re.I)
TIME = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:am|pm)?\b", re.I)
NOT_INVOICE_DATE = re.compile(r"\b(due|expir|exp\b|valid|until|birth|dob)\w*", re.I)

BUSINESS_WORDS = re.compile(
    r"\b(s[do0]n\.?\s*bh[dor0]|bhd|enterprise|trading|mart|store|shop|restaurant|restoran|cafe|café|bakery|hardware|stationery|"
    r"book|pharmacy|farmasi|florist|supermarket|minimarket|hypermarket|holdings?|industries|marketing|services|ltd|pte|"
    r"inc|company|kedai|food|kitchen|gift|deco|machinery|electrical|motor|auto|optical|clinic|trading|plt|"
    r"(?:\(m\))|corporation|corp|resources|engineering|agency|centre|center|station|petrol|hotel)\b",
    re.I,
)
REGISTRATION = re.compile(r"co\.?\s*reg|company\s*no|roc\b|reg\.?\s*no|gst\s*(id|reg|no)|\(\s*[a-z]{0,3}\d{5,}[\w\- ]*\)|^\(?\d{5,}-?[a-z]\)?$", re.I)
NOT_MERCHANT = re.compile(
    r"receipt|invoice|\btax\b|copy|\btel\b|phone|fax|cashier|\bdate\b|\btime\b|\bno\b\s*[.:]|jalan|\bjln\b|lorong|"
    r"email|www\.|http|welcome|thank|\bgst\b|order|table|\bpos\b|counter|member|^\W*\d",
    re.I,
)
# "TAMAN" / "LOT" also appear in business names; only treat them as address words with a number nearby
ADDRESS = re.compile(r"\b(taman|lot|blok|block|unit|level|floor)\b.*\d|\d.*\b(taman|lot)\b|\b\d{5}\b", re.I)


@dataclass
class Candidate:
    value: str
    score: float
    line_index: int
    evidence: str
    page: int | None
    reasons: list[str] = field(default_factory=list)


def amounts_with_pos(line: str) -> list[tuple[int, str]]:
    """Amounts with the position of their first digit (a label such as "Total Rp" may consume the currency prefix)."""
    out = []
    for m in AMOUNT.finditer(line):
        digit = next((i for i in range(m.start(), m.end()) if line[i].isdigit()), m.start())
        out.append((digit, m.group(0).strip()))
    return out


def _first_amount_after(line: str, pos: int) -> str | None:
    for start, tok in amounts_with_pos(line):
        if start >= pos and to_decimal(tok) is not None and not PERCENT.match(line[start:start + len(tok) + 2]):
            return tok
    return None


def _confidence(best: Candidate, others: list[Candidate], base: float = 0.5) -> float:
    """Map a score margin to a confidence. A tiny margin means a real ambiguity."""
    competing = [c for c in others if to_decimal(c.value) != to_decimal(best.value)]
    margin = best.score - max((c.score for c in competing), default=0.0)
    conf = base + min(0.4, 0.08 * best.score) + min(0.1, 0.05 * margin)
    if competing and margin < 1.0:
        conf = min(conf, 0.45)
    return round(max(0.05, min(conf, 0.95)), 2)


class ReceiptExtractor:
    name = "receipt-rules"
    version = RECEIPT_VERSION

    def extract(self, pages: list[tuple[int, str]], today: date | None = None) -> RawExtraction:
        return self.extract_with_model(pages, today)[0]

    def extract_with_model(self, pages: list[tuple[int, str]], today: date | None = None) -> tuple[RawExtraction, str | None]:
        """Extraction plus the version of the trained total model, when it chose the total (None = rules only)."""
        lines: list[tuple[int, str]] = []
        for page_no, text in pages:
            for raw in (text or "").splitlines():
                line = raw.strip()
                if line:
                    lines.append((page_no, line))
        out = RawExtraction(document_type="receipt")
        warnings: list[str] = []
        out.supplier_name = self._merchant(lines)
        out.invoice_date = self._date(lines, today or date.today())
        subtotal = self._labelled(lines, SUBTOTAL_LABEL)
        tax = self._tax(lines)
        out.subtotal, out.tax = subtotal, tax
        disc = self._labelled(lines, DISCOUNT_LABEL, at_start=True)
        out.discount = disc
        out.total = self._total(lines, subtotal, tax, warnings)
        model_version = None
        learned = self._model_total(lines, out.total, warnings)
        if learned is not None:
            out.total, model_version = learned
        out.line_items = self._line_items(lines)
        out.invoice_number = self._receipt_number(lines)
        out.warnings = warnings
        return out, model_version

    # ------------------------------------------------------------------ learned total
    @staticmethod
    def _model_total(lines: list[tuple[int, str]], rules_total: RawField, warnings: list[str]) -> tuple[RawField, str] | None:
        """Total chosen by the trained ranker (app/ml/total_ranker.py), or None to keep the rules' choice.

        The ranker only chooses among amounts printed on the receipt, so its value is always grounded.
        Its confidence is a calibrated estimate of P(correct), not a raw model score.
        """
        from app.core.config import get_settings
        from app.ml.total_ranker import load_ranker

        s = get_settings()
        if not s.total_model_enabled:
            return None
        ranker = load_ranker(s.total_model_path)
        if ranker is None:
            return None
        chosen = ranker.choose(lines)
        if chosen is None:
            return None
        best, conf, close = chosen
        conf = round(max(0.05, min(conf, 0.95)), 2)
        if close:
            warnings.append(f"total ambiguous: model chose {best.token}, alternatives {', '.join(c.token for c in close)}")
        rv = to_decimal(rules_total.value)
        if rv is not None and abs(rv - best.value) > Decimal("0.005"):
            warnings.append(f"total: model chose {best.token} (confidence {conf:.2f}); rules chose {rules_total.value}")
        return RawField(value=best.token, evidence=best.line[:200], page=best.page, confidence=conf), ranker.version

    # ------------------------------------------------------------------ total
    def _total(self, lines: list[tuple[int, str]], subtotal: RawField, tax: RawField, warnings: list[str]) -> RawField:
        n = max(len(lines), 1)
        cands: list[Candidate] = []
        payments: list[Decimal] = []
        change: Decimal | None = None
        for i, (page, line) in enumerate(lines):
            if CHANGE_LABEL.search(line):
                tok = _first_amount_after(line, CHANGE_LABEL.search(line).end())  # type: ignore[union-attr]
                change = to_decimal(tok) if tok else change
                continue
            if PAYMENT_LABEL.search(line) and not re.search(r"total", line, re.I):
                tok = _first_amount_after(line, 0)
                if tok and to_decimal(tok) is not None:
                    payments.append(to_decimal(tok))  # type: ignore[arg-type]
                continue
            if TOTAL_EXCLUDE.search(line):
                continue
            for pattern, weight in TOTAL_LABELS:
                m = pattern.search(line)
                if not m:
                    continue
                tok = _first_amount_after(line, m.end())
                evidence = line
                if tok is None and i + 1 < len(lines) and not any(p.search(lines[i + 1][1]) for p, _ in TOTAL_LABELS):
                    nxt = lines[i + 1][1]
                    if amounts_with_pos(nxt) and len(re.findall(r"[A-Za-z]{3,}", nxt)) <= 1:
                        tok = _first_amount_after(nxt, 0)
                        evidence = f"{line} {nxt}"
                if tok is None:
                    m2 = PLAIN_INT.search(line, m.end())
                    tok = m2.group(0) if m2 else None
                    weight -= 1.0
                if tok is not None and to_decimal(tok) is not None:
                    c = Candidate(tok, weight + 0.8 * (i / n), i, evidence, page, [f"label:{m.group(0).strip()}"])
                    cands.append(c)
                break
        if not cands and payments:
            # no labelled total: cash - change, or the card payment, is the best available evidence
            pay = max(payments)
            value = pay - change if change is not None and change < pay else pay
            idx = next((i for i, (_, ln) in enumerate(lines) if PAYMENT_LABEL.search(ln)), n - 1)
            cands.append(Candidate(f"{value:.2f}" if value != value.to_integral_value() or "." in str(pay) else str(value),
                                   1.5, idx, lines[idx][1], lines[idx][0], ["derived:payment-minus-change"]))
        if not cands:
            return RawField()
        # Malaysian / Singaporean receipts round the payable total to 0.05 after a "ROUNDING" line:
        # a total printed after that line is the amount actually paid
        rounding_idx = max((i for i, (_, ln) in enumerate(lines) if re.search(r"round", ln, re.I)), default=None)
        if rounding_idx is not None:
            for c in cands:
                if c.line_index > rounding_idx:
                    c.score += 1.0
                    c.reasons.append("after-rounding")
        s, t = to_decimal(subtotal.value), to_decimal(tax.value)
        for c in cands:
            v = to_decimal(c.value)
            if v is None:
                continue
            if s is not None and t is not None and abs(s + t - v) <= Decimal("0.05"):
                c.score += 1.5
                c.reasons.append("subtotal+tax")
            if s is not None and abs(s - v) <= Decimal("0.005") and t in (None, Decimal(0)):
                c.score += 0.5
            if any(abs(p - v) <= Decimal("0.005") for p in payments):
                c.score += 1.0
                c.reasons.append("matches-payment")
            if change is not None and any(abs(p - change - v) <= Decimal("0.005") for p in payments):
                c.score += 1.5
                c.reasons.append("payment-minus-change")
            # the same amount printed on several total lines is strong evidence
            c.score += 0.4 * (sum(1 for o in cands if to_decimal(o.value) == v) - 1)
        cands.sort(key=lambda c: c.score, reverse=True)
        best = cands[0]
        conf = _confidence(best, cands[1:])
        alts = sorted({c.value for c in cands[1:4] if to_decimal(c.value) != to_decimal(best.value)})
        if alts and conf <= 0.45:
            warnings.append(f"total ambiguous: chose {best.value} ({', '.join(best.reasons)}), alternatives {', '.join(alts)}")
        return RawField(value=best.value, evidence=best.evidence[:200], page=best.page, confidence=conf)

    # ------------------------------------------------------------------ other amounts
    def _labelled(self, lines: list[tuple[int, str]], label: re.Pattern[str], at_start: bool = False) -> RawField:
        best: Candidate | None = None
        for i, (page, line) in enumerate(lines):
            m = label.search(line)
            if not m or (at_start and m.start() > 2):
                continue
            tok = _first_amount_after(line, m.end())
            if tok is None:
                continue
            c = Candidate(tok, 1.0, i, line, page)
            if best is None or i >= best.line_index:  # the summary block is at the bottom
                best = c
        if best is None:
            return RawField()
        return RawField(value=best.value, evidence=best.evidence[:200], page=best.page, confidence=0.6)

    def _tax(self, lines: list[tuple[int, str]]) -> RawField:
        best: Candidate | None = None
        for i, (page, line) in enumerate(lines):
            m = TAX_LABEL.search(line)
            if not m or TAX_EXCLUDE.search(line):
                continue
            pct = PERCENT.search(line)
            tok = None
            for start, cand in amounts_with_pos(line):
                if start < m.start() and not re.search(r"includes?|incl", line, re.I):
                    continue
                if pct and pct.start() <= start < pct.end():
                    continue
                if to_decimal(cand) is not None:
                    tok = cand
            if tok is None:
                continue
            score = 1.0 + (0.5 if pct else 0) + (0.5 if re.search(r"amt|amount|total", line, re.I) else 0)
            c = Candidate(tok, score, i, line, page)
            if best is None or c.score > best.score or (c.score == best.score and i > best.line_index):
                best = c
        if best is None:
            return RawField()
        return RawField(value=best.value, evidence=best.evidence[:200], page=best.page, confidence=0.6)

    # ------------------------------------------------------------------ date
    def _date(self, lines: list[tuple[int, str]], today: date) -> RawField:
        n = max(len(lines), 1)
        cands: list[Candidate] = []
        for i, (page, line) in enumerate(lines):
            for pat in DATE_PATTERNS:
                for m in pat.finditer(line):
                    parsed = parse_date(m.group(0))
                    if not parsed.value or not (2000 <= parsed.value.year <= today.year + 1):
                        continue
                    score = 1.0
                    reasons = []
                    if DATE_LABEL.search(line):
                        score += 3
                        reasons.append("date-label")
                    if TIME.search(line):
                        score += 2
                        reasons.append("time-on-line")
                    if NOT_INVOICE_DATE.search(line):
                        score -= 3
                    if parsed.value > today:
                        score -= 2
                    score += 1.0 * (1 - i / n)
                    cands.append(Candidate(parsed.raw or m.group(0), score, i, line, page, reasons))
        if not cands:
            return RawField()
        cands.sort(key=lambda c: c.score, reverse=True)
        best = cands[0]
        others = [c for c in cands[1:] if parse_date(c.value).value != parse_date(best.value).value]
        conf = 0.75 if not others or best.score - others[0].score >= 1 else 0.45
        if parse_date(best.value).ambiguous:
            conf = min(conf, 0.5)
        return RawField(value=best.value, evidence=best.evidence[:200], page=best.page, confidence=conf)

    # ------------------------------------------------------------------ merchant
    def _merchant(self, lines: list[tuple[int, str]]) -> RawField:
        top = lines[:14]
        cands: list[Candidate] = []
        for i, (page, line) in enumerate(top):
            text = re.sub(r"^[^A-Za-z0-9(]+", "", line).strip(" :.-")
            letters = re.findall(r"[A-Za-z]", text)
            if len(letters) < 4 or NOT_MERCHANT.search(text) or REGISTRATION.search(text) or ADDRESS.search(text):
                continue
            if DATE_PATTERNS[0].search(text) or len(AMOUNT.findall(text)) >= 1:
                continue
            junk = len(re.findall(r"[^A-Za-z0-9\s&.,'()\-/@]", text)) / max(len(text), 1)
            if junk > 0.15:
                continue
            upper = sum(1 for ch in letters if ch.isupper()) / len(letters)
            score = 1.5 * (1 - i / len(top))
            reasons = []
            if BUSINESS_WORDS.search(text):
                score += 3
                reasons.append("business-word")
            nxt = top[i + 1][1] if i + 1 < len(top) else ""
            if REGISTRATION.search(nxt):
                score += 2
                reasons.append("registration-below")
            if upper >= 0.7:
                score += 1.5
            elif upper < 0.3:
                score -= 3  # handwritten / stamped names on scans are lower-case
            digits = len(re.findall(r"\d", text)) / max(len(text), 1)
            if digits > 0.25:
                score -= 2
            if len(text) < 5:
                score -= 1
            cands.append(Candidate(text, score, i, line, page, reasons))
        if not cands:
            return RawField()
        cands.sort(key=lambda c: c.score, reverse=True)
        best = cands[0]
        conf = 0.7 if best.reasons else 0.4
        if len(cands) > 1 and best.score - cands[1].score < 1:
            conf = min(conf, 0.45)
        return RawField(value=canonical_legal_suffix(best.value)[:120], evidence=best.evidence[:200], page=best.page, confidence=conf)

    # ------------------------------------------------------------------ receipt / invoice number
    @staticmethod
    def _receipt_number(lines: list[tuple[int, str]]) -> RawField:
        pat = re.compile(r"\b(?:receipt|invoice|inv|bill|doc|trans(?:action)?|order|check|chk|no)\b\.?\s*(?:no|number|#)?\.?\s*[:#]\s*([A-Z0-9][A-Z0-9\-/]{2,24})", re.I)
        for page, line in lines[:40]:
            m = pat.search(line)
            if m and re.search(r"\d", m.group(1)):
                return RawField(value=m.group(1), evidence=line[:200], page=page, confidence=0.55)
        return RawField()

    # ------------------------------------------------------------------ line items
    def _line_items(self, lines: list[tuple[int, str]]) -> list[RawLineItem]:
        """Receipt rows: ``[qty] description [qty|1X] [unit price] amount``, amount right-most.

        Rows are read until the first total / subtotal line. Rows whose text is mostly
        noise (photo background read by OCR) or that carry a summary label are skipped.
        """
        items: list[RawLineItem] = []
        for page, line in lines:
            if items and (SUBTOTAL_LABEL.search(line) or any(p.search(line) for p, _ in TOTAL_LABELS)):
                break
            if NON_ITEM.search(line):
                continue
            item = parse_receipt_row(line)
            if item is not None:
                item.page = page
                items.append(item)
        return items


LEGAL_SUFFIX_OCR = re.compile(r"\bS[DO0]N\.?\s*-?\s*BH[DOR0]\b\.?", re.I)


def canonical_legal_suffix(name: str) -> str:
    """Repair the most common OCR confusion in Malaysian company suffixes ("SON BHD", "SDN BHO" -> "SDN BHD").

    Only the fixed legal suffix is rewritten; the trading name itself is never altered.
    """
    return LEGAL_SUFFIX_OCR.sub("SDN BHD", name)


ROW_TAIL_NOISE = re.compile(r"^(?:[^\w\s]{1,6}|[a-z]{1,4}|[^\w\s]{0,2}\s*[a-z]{1,3})$")
ROW_QTY = re.compile(r"^(?:x\s*)?(\d{1,3})(?:\s*[xX])?$")


def parse_receipt_row(line: str) -> RawLineItem | None:
    text = re.sub(r"[\s=|~_*\-]+$", "", line.strip())
    found = [(m.start(), m.end(), m.group(0).strip()) for m in AMOUNT.finditer(text)]
    if not found:
        return None
    a_start, a_end, amount = found[-1]
    tail = text[a_end:].strip()
    if tail and not ROW_TAIL_NOISE.match(tail):
        return None  # the amount must be the right-most token (a short OCR noise tail from the photo edge is tolerated)
    if to_decimal(amount) is None or to_decimal(amount) <= 0:
        return None
    unit_price = None
    head = text[:a_start].rstrip()
    if len(found) >= 2 and found[-2][1] <= a_start and not text[found[-2][1]:a_start].strip(" @x"):
        unit_price = found[-2][2]
        head = text[: found[-2][0]].rstrip()
    tokens = head.split()
    qty = None
    if tokens and ROW_QTY.match(tokens[0]) and len(tokens) > 1:
        qty = ROW_QTY.match(tokens[0]).group(1)  # type: ignore[union-attr]
        tokens = tokens[1:]
    if tokens and ROW_QTY.match(tokens[-1]) and len(tokens) > 1:
        qty = qty or ROW_QTY.match(tokens[-1]).group(1)  # type: ignore[union-attr]
        tokens = tokens[:-1]
    desc = " ".join(tokens).strip(" .:-|")
    letters = len(re.findall(r"[A-Za-z]", desc))
    visible = len(re.sub(r"\s", "", desc)) or 1
    if letters < 3 or letters / visible < 0.6:
        return None
    if len(re.findall(r"[^A-Za-z0-9\s&.,'()\-/%+]", desc)) > 2:
        return None
    return RawLineItem(description=desc[:200], quantity=qty, unit_price=unit_price, amount=amount, evidence=line[:200])
