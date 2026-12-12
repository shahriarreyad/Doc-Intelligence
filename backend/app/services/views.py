"""Convert ORM invoices into engine views (validation / verification inputs)."""
from __future__ import annotations

from app.models import Invoice
from app.validation.engine import InvoiceView, LineView


def invoice_view(inv: Invoice) -> InvoiceView:
    meta = inv.quality or {}
    return InvoiceView(
        document_type=inv.document_class,
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        supplier_name=inv.supplier_name,
        customer_name=inv.customer_name,
        currency=inv.currency,
        subtotal=inv.subtotal,
        tax=inv.tax,
        tax_rate=inv.tax_rate,
        discount=inv.discount,
        shipping=inv.shipping,
        other_charges=inv.other_charges,
        total=inv.total,
        line_items=[
            LineView(li.position, li.description, li.quantity, li.unit_price, li.amount, li.tax) for li in inv.line_items
        ],
        field_evidence=inv.field_evidence or {},
        field_confidence={k: float(v) for k, v in (inv.field_confidence or {}).items() if v is not None},
        ungrounded_fields=list(meta.get("ungrounded_fields", [])),
        ambiguous_fields=list(meta.get("ambiguous_fields", [])),
        human_verified_fields=list(meta.get("human_verified_fields", [])),
    )
