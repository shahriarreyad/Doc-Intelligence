"""Deterministic normalisation of extracted values (amounts, dates, currency, ids)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ISO_CURRENCIES = {
    "USD", "EUR", "GBP", "JPY", "CNY", "INR", "AUD", "CAD", "CHF", "SGD", "MYR", "IDR", "HKD", "NZD", "SEK", "NOK",
    "DKK", "ZAR", "AED", "SAR", "BDT", "PKR", "THB", "PHP", "KRW", "BRL", "MXN", "TRY", "PLN", "CZK", "EGP", "NGN",
    "KES", "VND", "QAR", "KWD", "ILS", "RUB",
}
# Unambiguous symbols / local abbreviations only. "$" and "¥" are deliberately absent:
# they are shared by several currencies and must not be mapped without other evidence.
SYMBOL_TO_ISO = {"€": "EUR", "£": "GBP", "₹": "INR", "RM": "MYR", "Rp": "IDR", "৳": "BDT", "₩": "KRW", "₱": "PHP",
                 "฿": "THB", "zł": "PLN", "R$": "BRL", "S$": "SGD", "A$": "AUD", "C$": "CAD", "HK$": "HKD",
                 "US$": "USD", "Tk": "BDT"}
NAME_TO_ISO = {"euro": "EUR", "euros": "EUR", "dollars": None, "ringgit": "MYR", "rupiah": "IDR", "pounds sterling": "GBP",
               "rupees": "INR", "taka": "BDT", "yen": "JPY", "swiss francs": "CHF"}

_AMOUNT_RE = re.compile(r"[-(]?\s*[\d][\d.,' ]*\d|[-(]?\d")
CENT = Decimal("0.01")


def to_decimal(value: object) -> Decimal | None:
    """Parse a monetary/numeric value. Returns None (never 0) when it cannot be parsed."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    text = str(value).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-") or text.endswith("-")
    match = _AMOUNT_RE.search(text.replace(" ", " "))
    if not match:
        return None
    num = match.group(0).strip("-( ").replace(" ", "").replace("'", "")
    if not num:
        return None
    # decide decimal separator: the last of '.' or ',' followed by 1-2 digits (or 3 for qty) is decimal
    last_dot, last_comma = num.rfind("."), num.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        if last_comma > last_dot:  # 1.234,56
            num = num.replace(".", "").replace(",", ".")
        else:  # 1,234.56
            num = num.replace(",", "")
    elif last_comma >= 0:
        decimals = len(num) - last_comma - 1
        if num.count(",") == 1 and decimals in (1, 2):
            num = num.replace(",", ".")  # 12,50
        else:
            num = num.replace(",", "")  # 1,234 or 1,234,567
    elif num.count(".") > 1:
        head, _, tail = num.rpartition(".")
        num = head.replace(".", "") + ("." + tail if len(tail) <= 2 else tail)
    try:
        result = Decimal(num)
    except InvalidOperation:
        return None
    return -result if negative else result


def money(value: Decimal | None) -> Decimal | None:
    return None if value is None else value.quantize(CENT, rounding=ROUND_HALF_UP)


def amount_variants(value: Decimal) -> set[str]:
    """String forms of an amount as it might appear in a document (for grounding checks)."""
    q = money(abs(value))
    assert q is not None
    plain = f"{q:.2f}"
    with_commas = f"{q:,.2f}"
    european = with_commas.replace(",", "X").replace(".", ",").replace("X", ".")
    variants = {plain, with_commas, european, european.replace(".", " "), plain.replace(".", ",")}
    if "." in plain:
        variants.add(plain.rstrip("0").rstrip("."))  # spreadsheet floats: 3254.9
    if q == q.to_integral_value():
        variants |= {f"{int(q)}", f"{int(q):,}"}
    return variants


# --------------------------------------------------------------------------- dates
@dataclass
class ParsedDate:
    value: date | None
    ambiguous: bool = False
    raw: str | None = None


_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december"
DATE_PATTERNS = [
    re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b"),  # ISO
    re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b"),  # d/m/y or m/d/y
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/.]*({_MONTHS})[a-z]*\.?[\s\-/.,]*(\d{{2,4}})\b", re.I),
    re.compile(rf"\b({_MONTHS})[a-z]*\.?[\s\-/.]*(\d{{1,2}})(?:st|nd|rd|th)?,?[\s\-/.]*(\d{{2,4}})\b", re.I),
]
_MONTH_INDEX = {m[:3]: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if n < 100 and n < 70 else (n + 1900 if n < 100 else n)


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        if not 1900 <= y <= 2100:
            return None
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(value: object, *, dayfirst: bool = True) -> ParsedDate:
    """Parse a date string. Numeric d/m vs m/d ambiguity is reported, not hidden."""
    if value is None:
        return ParsedDate(None)
    if isinstance(value, datetime):
        return ParsedDate(value.date(), raw=value.isoformat())
    if isinstance(value, date):
        return ParsedDate(value, raw=value.isoformat())
    text = str(value).strip()
    if not text:
        return ParsedDate(None)
    for idx, pattern in enumerate(DATE_PATTERNS):
        m = pattern.search(text)
        if not m:
            continue
        g = m.groups()
        if idx == 0:
            d = _safe_date(int(g[0]), int(g[1]), int(g[2]))
            if d:
                return ParsedDate(d, raw=m.group(0))
        elif idx == 1:
            a, b, y = int(g[0]), int(g[1]), _year(g[2])
            if a > 12 and b <= 12:
                return ParsedDate(_safe_date(y, b, a), raw=m.group(0))
            if b > 12 and a <= 12:
                return ParsedDate(_safe_date(y, a, b), raw=m.group(0))
            d = _safe_date(y, b, a) if dayfirst else _safe_date(y, a, b)
            if d:
                return ParsedDate(d, ambiguous=a != b, raw=m.group(0))
        elif idx == 2:
            d = _safe_date(_year(g[2]), _MONTH_INDEX[g[1][:3].lower()], int(g[0]))
            if d:
                return ParsedDate(d, raw=m.group(0))
        else:
            d = _safe_date(_year(g[2]), _MONTH_INDEX[g[0][:3].lower()], int(g[1]))
            if d:
                return ParsedDate(d, raw=m.group(0))
    return ParsedDate(None, raw=text)


# --------------------------------------------------------------------------- currency / ids / names
def normalize_currency(value: object, evidence_text: str | None = None) -> str | None:
    """Return an ISO-4217 code only when there is explicit evidence for it."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    upper = text.upper()
    if upper in ISO_CURRENCIES:
        return upper
    for sym, iso in sorted(SYMBOL_TO_ISO.items(), key=lambda kv: -len(kv[0])):
        if text == sym or text.upper() == sym.upper():
            return iso
    iso = NAME_TO_ISO.get(text.lower())
    return iso


def detect_currency(text: str) -> tuple[str | None, str | None]:
    """Find explicit currency evidence in raw text. Returns (iso, evidence) or (None, None)."""
    m = re.search(r"\bcurrency\s*[:\-]?\s*([A-Z]{3})\b", text, re.I)
    if m and m.group(1).upper() in ISO_CURRENCIES:
        return m.group(1).upper(), m.group(0)
    codes = re.findall(r"(?<![A-Z])(" + "|".join(sorted(ISO_CURRENCIES)) + r")(?![A-Z])", text)
    if codes:
        best = max(set(codes), key=codes.count)
        return best, best
    for sym, iso in sorted(SYMBOL_TO_ISO.items(), key=lambda kv: -len(kv[0])):
        if sym.isalpha():
            if re.search(rf"(?<![A-Za-z]){re.escape(sym)}\s?\d", text):
                return iso, sym
        elif sym in text:
            return iso, sym
    return None, None


def normalize_invoice_number(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    # strip printed labels ("Invoice No:", "Inv #", "No.") but never an "INV" prefix that is part of the number
    text = re.sub(r"^(?:invoice|inv\.?)\s*(?:no\.?|number|num|#)\s*[:#.]?\s*", "", text, flags=re.I)
    text = re.sub(r"^(?:invoice\s*[:#]|no\.|number\s*:|#)\s*", "", text, flags=re.I)
    text = text.strip(" #:.")
    return text or None


def invoice_number_key(value: object) -> str | None:
    """Matching key: uppercase alphanumerics only (INV-0012 == inv 0012)."""
    norm = normalize_invoice_number(value)
    if not norm:
        return None
    key = re.sub(r"[^A-Z0-9]", "", norm.upper())
    return key or None


_COMPANY_SUFFIX = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|plc|gmbh|sdn|bhd|co|corp|corporation|company|pte|pvt|sa|ag|bv)\b\.?", re.I
)


def normalize_party_name(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split()).strip(" ,:;-")
    return text[:300] or None


def party_key(value: object) -> str | None:
    """Comparison key for supplier/customer names (case, punctuation and legal suffix insensitive)."""
    text = normalize_party_name(value)
    if not text:
        return None
    text = _COMPANY_SUFFIX.sub("", text.lower())
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    return " ".join(text.split()) or None
