"""Build synthetic test documents in memory (reuses the dataset generator)."""
from __future__ import annotations

import copy
import io
import random
import tempfile
from decimal import Decimal
from pathlib import Path

import generate_invoices as gen  # from scripts/ (added to sys.path in conftest)


def invoice(idx: int = 1, layout: str | None = None, seed: int = 7, **changes) -> gen.InvoiceGT:
    inv = gen.make_invoice(idx, random.Random(seed + idx))
    if layout:
        inv.layout = layout
        if layout == "european":
            inv.currency = "EUR"
    for k, v in changes.items():
        setattr(inv, k, v)
    return inv


def _tmp(suffix: str) -> Path:
    fd = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    fd.close()
    return Path(fd.name)


def pdf_bytes(inv: gen.InvoiceGT) -> bytes:
    p = _tmp(".pdf")
    gen.render_pdf(inv, p)
    return p.read_bytes()


def scanned_pdf_bytes(inv: gen.InvoiceGT) -> bytes:
    p, s = _tmp(".pdf"), _tmp(".pdf")
    gen.render_pdf(inv, p)
    pages = [gen.degrade(img, random.Random(1), "scan") for img in gen.pdf_to_images(p, 150)]
    gen.images_to_pdf(pages, s)
    return s.read_bytes()


def image_bytes(inv: gen.InvoiceGT, fmt: str = "PNG", rotate: int = 0) -> bytes:
    p = _tmp(".pdf")
    gen.render_pdf(inv, p)
    img = gen.pdf_to_images(p, 150)[0]
    if rotate:
        img = img.rotate(rotate, expand=True, fillcolor=255)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def xlsx_bytes(inv: gen.InvoiceGT, two_sheets: bool = True) -> bytes:
    p = _tmp(".xlsx")
    gen.write_xlsx(inv, p, two_sheets=two_sheets)
    return p.read_bytes()


def xls_bytes(inv: gen.InvoiceGT) -> bytes:
    p = _tmp(".xls")
    gen.write_xls(inv, p)
    return p.read_bytes()


def csv_bytes(inv: gen.InvoiceGT, encoding: str = "utf-8", delimiter: str = ",") -> bytes:
    p = _tmp(".csv")
    gen.write_csv(inv, p)
    text = p.read_text(encoding="utf-8")
    if delimiter != ",":
        text = text.replace(",", delimiter)
    return text.encode(encoding)


def with_total(inv: gen.InvoiceGT, delta: str) -> gen.InvoiceGT:
    v = copy.deepcopy(inv)
    v.total = str(gen.q(Decimal(v.total) + Decimal(delta)))
    return v
