from datetime import date
from decimal import Decimal

import pytest

from app.extraction.normalization import (
    detect_currency,
    invoice_number_key,
    normalize_currency,
    normalize_invoice_number,
    parse_date,
    party_key,
    to_decimal,
)


@pytest.mark.parametrize("raw,expected", [
    ("1,234.56", "1234.56"), ("1.234,56", "1234.56"), ("12,50", "12.50"), ("1,234", "1234"), ("$ 99.90", "99.90"),
    ("EUR 4.471,43", "4471.43"), ("(12.00)", "-12.00"), ("-5", "-5"), ("1 234,56", "1234.56"), (42, "42"), (3.5, "3.5"),
    ("RM12.30", "12.30"), ("1,234,567.89", "1234567.89"),
])
def test_to_decimal(raw, expected):
    assert to_decimal(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "abc", "n/a", True])
def test_to_decimal_returns_none_not_zero(raw):
    assert to_decimal(raw) is None


@pytest.mark.parametrize("raw,expected,ambiguous", [
    ("2024-06-12", date(2024, 6, 12), False), ("14.08.2025", date(2025, 8, 14), False), ("08 Dec 2024", date(2024, 12, 8), False),
    ("June 8, 2024", date(2024, 6, 8), False), ("25/01/2025", date(2025, 1, 25), False), ("01/25/2025", date(2025, 1, 25), False),
    ("03/04/2025", date(2025, 4, 3), True), ("Date: 5th March 2024", date(2024, 3, 5), False),
])
def test_parse_date(raw, expected, ambiguous):
    pd = parse_date(raw)
    assert pd.value == expected
    assert pd.ambiguous is ambiguous


def test_parse_date_invalid():
    assert parse_date("31/31/2024").value is None
    assert parse_date("not a date").value is None


def test_currency_never_inferred_from_dollar_sign():
    assert normalize_currency("$") is None
    assert detect_currency("Total $ 120.00") == (None, None)
    assert normalize_currency("usd") == "USD"
    assert normalize_currency("€") == "EUR"
    assert detect_currency("TOTAL RM 12.00")[0] == "MYR"
    assert detect_currency("Currency: GBP")[0] == "GBP"


def test_invoice_number_normalisation_keeps_prefix():
    assert normalize_invoice_number("INV872246") == "INV872246"
    assert normalize_invoice_number("Invoice No: INV-1") == "INV-1"
    assert invoice_number_key("inv-2024 001") == invoice_number_key("INV2024001") == "INV2024001"


def test_party_key_ignores_case_punctuation_suffix():
    assert party_key("Northwind Analytics Ltd.") == party_key("NORTHWIND ANALYTICS") == "northwind analytics"
