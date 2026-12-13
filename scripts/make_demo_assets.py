#!/usr/bin/env python
"""Generate the fixed, fictional sample documents used for the DocuMind AI demo recording.

Every value is deterministic and fictional; companies, people and amounts are invented.
The documents are drawn with the same functions as the evaluation corpus
(scripts/generate_invoices.py), so they match what the pipeline has been tested on.

Output: demo-assets/{invoices,receipts,spreadsheets}/ and demo-assets/expected_values.json

Usage:
    python scripts/make_demo_assets.py
"""
from __future__ import annotations

import csv
import json
import random
import sys
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_invoices import InvoiceGT, degrade, images_to_pdf, pdf_to_images, q, render_pdf  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo-assets"
TAX_RATE = Decimal("0.08")


def invoice(id_: str, number: str, day: date, supplier: str, address: str, customer: str, items: list[tuple[str, int, str]],
            layout: str, total_override: str | None = None) -> InvoiceGT:
    lines = []
    for desc, qty, price in items:
        p = Decimal(price)
        lines.append({"description": desc, "quantity": str(qty), "unit_price": f"{p:.2f}", "amount": f"{q(p * qty):.2f}"})
    subtotal = sum((Decimal(li["amount"]) for li in lines), Decimal(0))
    tax = q(subtotal * TAX_RATE)
    total = q(subtotal + tax)
    return InvoiceGT(id=id_, invoice_number=number, invoice_date=day.isoformat(), supplier_name=supplier,
                     supplier_address=address, customer_name=customer, currency="USD", tax_rate="8",
                     subtotal=f"{subtotal:.2f}", discount=None, shipping=None, tax=f"{tax:.2f}",
                     total=total_override or f"{total:.2f}", line_items=lines, layout=layout,
                     anomalies=["total_mismatch"] if total_override else [])


PRODUCTS = [
    ("A4 copy paper, 80 gsm (box of 5 reams)", "38.50"), ("Ballpoint pens, blue (pack of 50)", "12.90"),
    ("Stapler, heavy duty", "24.75"), ("Staples 26/6 (box of 5000)", "3.20"), ("Lever arch file, black", "4.15"),
    ("Sticky notes 76x76 mm (12 pads)", "9.60"), ("Whiteboard markers (set of 8)", "11.40"),
    ("Desk organiser, mesh", "18.30"), ("Printer toner, black (high yield)", "89.00"), ("Laminating pouches A4 (100)", "15.75"),
    ("Document wallets (pack of 25)", "8.95"), ("Highlighters, assorted (pack of 6)", "5.80"),
    ("Paper shredder bags (pack of 20)", "14.20"), ("Envelopes C4, self-seal (250)", "21.60"),
    ("Correction tape (pack of 10)", "13.50"), ("USB flash drive 64 GB", "16.90"), ("Desk lamp, LED", "32.40"),
    ("Cable ties, nylon (pack of 100)", "4.60"), ("Packing tape, clear (6 rolls)", "10.80"),
    ("Archive storage boxes (pack of 10)", "27.30"), ("Clipboard, A4 foldover", "6.25"), ("Scissors, 21 cm", "3.95"),
    ("Hole punch, 2-hole", "9.10"), ("Bulldog clips 51 mm (pack of 10)", "4.40"), ("Notebook A5, ruled", "2.85"),
    ("Label printer tape 12 mm", "17.60"), ("Calculator, desktop 12-digit", "19.90"), ("Rubber bands, assorted (500 g)", "6.70"),
    ("Index dividers A4, 1-10", "3.30"), ("Monitor stand, adjustable", "45.00"), ("Mouse mat, gel wrist rest", "8.20"),
    ("Keyboard cleaning kit", "7.45"), ("Wireless mouse", "22.50"), ("Paper clips 33 mm (box of 1000)", "5.15"),
]


def build_invoices() -> dict[str, InvoiceGT]:
    qty = [5, 10, 2, 20, 12, 6, 4, 3, 2, 5, 8, 6, 3, 4, 2, 10, 1, 6, 4, 2, 5, 3, 2, 10, 24, 3, 2, 1, 12, 1, 4, 2, 6, 5]
    digital = invoice("demo-digital", "HOS-2025-04817", date(2025, 3, 14), "Harborline Office Supplies Ltd",
                      "14 Quayside Road, Port Avalon 20410", "Crescent Valley Logistics Inc",
                      [(d, n, p) for (d, p), n in zip(PRODUCTS, qty, strict=True)], "classic")
    scanned = invoice("demo-scanned", "SPE-7731", date(2025, 2, 27), "Summit Peak Engineering Pte Ltd",
                      "88 Foundry Lane, Westbrook 40322", "Northgate Retail Group",
                      [("Site survey and measurements", 1, "450.00"), ("Steel bracket fabrication", 12, "36.50"),
                       ("Installation labour (hours)", 16, "42.00"), ("Anchor bolts M12 (box)", 3, "28.40"),
                       ("Safety inspection report", 1, "180.00")], "modern")
    inconsistent = invoice("demo-inconsistent", "BMC-1092", date(2025, 3, 3), "Blue Meadow Catering Co.",
                           "5 Orchard Street, Lakeview 30118", "Riverside Medical Centre",
                           [("Staff lunch buffet (per person)", 40, "14.50"), ("Fresh fruit platters", 6, "22.00"),
                            ("Coffee and tea service", 40, "3.25"), ("Delivery and setup", 1, "35.00")],
                           "compact", total_override="1000.00")
    return {"digital": digital, "scanned": scanned, "inconsistent": inconsistent}


# --------------------------------------------------------------------------- receipts
def _font(size: int) -> ImageFont.FreeTypeFont:
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "cour.ttf", "LiberationMono-Regular.ttf"):
        for base in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/truetype/liberation")):
            if (base / name).exists():
                return ImageFont.truetype(str(base / name), size)
    return ImageFont.load_default()


def receipt_image(r: dict, seed: int) -> Image.Image:
    font, bold = _font(26), _font(30)
    width, pad, lh = 620, 30, 36
    rows: list[tuple[str, str, ImageFont.FreeTypeFont, bool]] = []  # left, right, font, centered
    for line in r["header"]:
        rows.append((line, "", bold if line == r["header"][0] else font, True))
    rows.append(("-" * 40, "", font, True))
    rows.append((f"Date: {r['date_printed']}  {r['time']}", "", font, False))
    rows.append((f"Receipt No: {r['receipt_no']}", "", font, False))
    rows.append((f"Cashier: {r['cashier']}", "", font, False))
    rows.append(("-" * 40, "", font, True))
    for desc, qty, price in r["items"]:
        amount = Decimal(price) * qty
        rows.append((f"{desc}", "", font, False))
        rows.append((f"  {qty} x {Decimal(price):.2f}", f"{amount:.2f}", font, False))
    rows.append(("-" * 40, "", font, True))
    rows.append(("SUBTOTAL", r["subtotal"], font, False))
    rows.append((f"SST {r['tax_rate']}%", r["tax"], font, False))
    rows.append(("TOTAL (RM)", r["total"], bold, False))
    for label, value in r["payment"]:
        rows.append((label, value, font, False))
    rows.append(("-" * 40, "", font, True))
    rows.append(("THANK YOU, PLEASE COME AGAIN", "", font, True))
    height = pad * 2 + lh * len(rows)
    img = Image.new("L", (width, height), 250)
    d = ImageDraw.Draw(img)
    y = pad
    for left, right, f, centered in rows:
        if centered:
            w = d.textlength(left, font=f)
            d.text(((width - w) / 2, y), left, font=f, fill=20)
        else:
            d.text((pad, y), left, font=f, fill=20)
            if right:
                w = d.textlength(right, font=f)
                d.text((width - pad - w, y), right, font=f, fill=20)
        y += lh
    # mild photo realism: paper tone, noise, slight rotation and blur; values stay readable
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).astype(np.float32) + rng.normal(0, 5, (height, width))
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    out = out.rotate(0.8 if seed % 2 else -0.6, expand=True, fillcolor=235, resample=Image.BICUBIC)
    return out.filter(ImageFilter.GaussianBlur(0.4))


def receipt(name: str, header: list[str], day: date, time_: str, no: str, cashier: str,
            items: list[tuple[str, int, str]], payment: str) -> dict:
    subtotal = sum((Decimal(p) * n for _, n, p in items), Decimal(0))
    tax = q(subtotal * Decimal("0.06"))
    total = q(subtotal + tax)
    if payment == "cash":
        cash = Decimal(50) if total < 50 else Decimal(100)
        pay = [("CASH", f"{cash:.2f}"), ("CHANGE", f"{cash - total:.2f}")]
    else:
        pay = [("CARD (VISA ****4821)", f"{total:.2f}")]
    return {"name": name, "header": header, "date": day.isoformat(), "date_printed": day.strftime("%d/%m/%Y"), "time": time_,
            "receipt_no": no, "cashier": cashier, "items": items, "subtotal": f"{subtotal:.2f}", "tax_rate": "6",
            "tax": f"{tax:.2f}", "total": f"{total:.2f}", "payment": pay, "currency": "MYR"}


def build_receipts() -> dict[str, dict]:
    return {
        "jpg": receipt("sample_receipt.jpg", ["GREENLEAF MINI MART SDN BHD", "No. 12, Jalan Cempaka 3", "Taman Seri Harmoni, 43000"],
                       date(2025, 3, 8), "18:42", "GL-208815", "AISHA", [("FRESH MILK 1L", 2, "6.90"), ("WHOLEMEAL BREAD", 1, "4.50"),
                       ("FREE RANGE EGGS 10S", 1, "8.20"), ("BANANAS 1KG", 1, "4.40")], "cash"),
        "png": receipt("sample_receipt.png", ["KOPI CORNER CAFE", "Lot 7, Plaza Damai", "Bandar Utama, 47800"],
                       date(2025, 2, 19), "09:15", "KC-55021", "MARCUS", [("FLAT WHITE", 2, "9.50"), ("BUTTER CROISSANT", 2, "6.80"),
                       ("MINERAL WATER", 1, "3.00")], "card"),
        "tiff": receipt("sample_receipt.tiff", ["BRIGHTSTAR HARDWARE SDN BHD", "No. 3, Jalan Industri 9", "Kawasan Perindustrian, 81200"],
                        date(2025, 1, 30), "14:07", "BH-90342", "RAVI", [("LED BULB 9W (4 PACK)", 2, "12.90"),
                        ("MASKING TAPE 24MM", 3, "3.60"), ("SANDPAPER ASSORTED", 1, "6.50")], "cash"),
    }


# --------------------------------------------------------------------------- spreadsheets
LEDGER_EXTRA = [
    ("ACM-3301", "2025-03-02", "Acorn Cleaning Services", "Crescent Valley Logistics Inc", "320.00", "25.60", "345.60"),
    ("TLX-0457", "2025-03-09", "Tidelux Printing House", "Northgate Retail Group", "1180.00", "94.40", "1274.40"),
    ("WFP-2210", "2025-03-11", "Westfield Packaging Co", "Riverside Medical Centre", "512.50", "41.00", "553.50"),
]
# the CSV holds a different set of records (April payables), so it does not duplicate the Excel ledger
CSV_ROWS = [
    ["ORC-5512", "2025-04-02", "Orchid Courier Services", "Crescent Valley Logistics Inc", "USD", "240.00", "19.20", "259.20"],
    ["PLM-0871", "2025-04-04", "Palmetto IT Solutions", "Northgate Retail Group", "USD", "1650.00", "132.00", "1782.00"],
    ["GRV-3340", "2025-04-07", "Greystone Facilities Ltd", "Riverside Medical Centre", "USD", "875.40", "70.03", "945.43"],
    ["SNW-1208", "2025-04-10", "Snowfield Water Co", "Crescent Valley Logistics Inc", "USD", "96.50", "7.72", "104.22"],
    ["KTR-6604", "2025-04-15", "Kestrel Travel Agency", "Northgate Retail Group", "USD", "2310.00", "184.80", "2494.80"],
    ["MPL-2291", "2025-04-18", "Maple Leaf Stationers", "Riverside Medical Centre", "USD", "128.75", "10.30", "139.05"],
]
LEDGER_HEADERS = ["Invoice Number", "Invoice Date", "Supplier", "Customer", "Currency", "Subtotal", "Tax", "Total"]


def ledger_rows(inv: dict[str, InvoiceGT]) -> tuple[list[list], dict]:
    d, s = inv["digital"], inv["scanned"]
    mismatched_total = f"{Decimal(s.total) + Decimal('50.00'):.2f}"
    rows = [
        [d.invoice_number, d.invoice_date, d.supplier_name, d.customer_name, "USD", d.subtotal, d.tax, d.total],
        [s.invoice_number, s.invoice_date, s.supplier_name, s.customer_name, "USD", s.subtotal, s.tax, mismatched_total],
        *[[n, dt, sup, cus, "USD", sub, tax, tot] for n, dt, sup, cus, sub, tax, tot in LEDGER_EXTRA],
    ]
    return rows, {"matching_row": d.invoice_number, "mismatched_row": s.invoice_number,
                  "mismatch": {"field": "total", "ledger": mismatched_total, "invoice": s.total}}


def write_ledger_xlsx(rows: list[list], path: Path) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ledger"
    ws.append(LEDGER_HEADERS)
    for r in rows:
        ws.append([r[0], date.fromisoformat(r[1]), r[2], r[3], r[4], float(r[5]), float(r[6]), float(r[7])])
    wb.save(path)


def write_ledger_xls(rows: list[list], path: Path) -> None:
    import xlwt  # writes the real legacy BIFF .xls format

    wb = xlwt.Workbook()
    ws = wb.add_sheet("Ledger")
    date_style = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for c, h in enumerate(LEDGER_HEADERS):
        ws.write(0, c, h)
    for i, r in enumerate(rows, start=1):
        ws.write(i, 0, r[0])
        ws.write(i, 1, date.fromisoformat(r[1]), date_style)
        for c in (2, 3, 4):
            ws.write(i, c, r[c])
        for c in (5, 6, 7):
            ws.write(i, c, float(r[c]))
    wb.save(str(path))


def main() -> None:
    for sub in ("invoices", "receipts", "spreadsheets"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    invs = build_invoices()
    expected: dict = {"generator": "scripts/make_demo_assets.py", "note": "all companies, people and amounts are fictional",
                      "invoices": {}, "receipts": {}, "spreadsheets": {}}

    p = OUT / "invoices" / "sample_invoice_digital.pdf"
    render_pdf(invs["digital"], p)
    expected["invoices"][p.name] = asdict(invs["digital"])

    tmp = OUT / "invoices" / "_scan_source.pdf"
    render_pdf(invs["scanned"], tmp)
    rng = random.Random(7)
    images_to_pdf([degrade(img, rng, "scan") for img in pdf_to_images(tmp, 200)], OUT / "invoices" / "sample_invoice_scanned.pdf")
    tmp.unlink()
    expected["invoices"]["sample_invoice_scanned.pdf"] = asdict(invs["scanned"])

    # duplicate: the same invoice re-sent as a new file (different bytes, identical invoice fields)
    dup = OUT / "invoices" / "sample_invoice_duplicate.pdf"
    with fitz.open(p) as doc:
        doc.set_metadata({**doc.metadata, "subject": "Re-sent copy of HOS-2025-04817", "title": "Invoice HOS-2025-04817 (copy)"})
        doc.save(dup)
    expected["invoices"][dup.name] = {**asdict(invs["digital"]), "id": "demo-duplicate",
                                      "duplicate_of_file": "sample_invoice_digital.pdf"}

    p = OUT / "invoices" / "sample_invoice_inconsistent.pdf"
    render_pdf(invs["inconsistent"], p)
    inc = asdict(invs["inconsistent"])
    sub, tax = Decimal(inc["subtotal"]), Decimal(inc["tax"])
    inc["correct_total"] = f"{sub + tax:.2f}"
    expected["invoices"][p.name] = inc

    for kind, r in build_receipts().items():
        img = receipt_image(r, seed={"jpg": 1, "png": 2, "tiff": 3}[kind])
        path = OUT / "receipts" / r["name"]
        if kind == "jpg":
            img.save(path, quality=88)
        elif kind == "png":
            img.save(path)
        else:
            img.save(path, compression="tiff_deflate")
        expected["receipts"][r["name"]] = {k: v for k, v in r.items() if k not in ("name", "header")} | {"store": r["header"][0]}

    rows, info = ledger_rows(invs)
    write_ledger_xlsx(rows, OUT / "spreadsheets" / "sample_invoice_ledger.xlsx")
    write_ledger_xls(rows, OUT / "spreadsheets" / "sample_invoice_ledger.xls")
    with (OUT / "spreadsheets" / "sample_financial_data.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(LEDGER_HEADERS)
        w.writerows(CSV_ROWS)
    ledger = {"headers": LEDGER_HEADERS, "rows": rows, **info}
    expected["spreadsheets"]["sample_invoice_ledger.xlsx"] = ledger
    expected["spreadsheets"]["sample_invoice_ledger.xls"] = {**ledger, "note": "same records as the .xlsx, in the legacy BIFF format"}
    expected["spreadsheets"]["sample_financial_data.csv"] = {"headers": LEDGER_HEADERS, "rows": CSV_ROWS}

    (OUT / "expected_values.json").write_text(json.dumps(expected, indent=1), encoding="utf-8")
    for f in sorted(OUT.rglob("*")):
        if f.is_file():
            print(f"{f.relative_to(ROOT)}  {f.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
