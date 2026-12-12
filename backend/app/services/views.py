"""Convert ORM invoices into engine views (validation / verification inputs)."""
from __future__ import annotations

from app.extraction.schemas import NormalizedInvoice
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


def view_from_normalized(n: NormalizedInvoice) -> InvoiceView:
    """Validation view of an in-memory extraction result (no database row needed)."""
    return InvoiceView(
        document_type=n.document_type,
        invoice_number=n.invoice_number,
        invoice_date=n.invoice_date,
        supplier_name=n.supplier_name,
        customer_name=n.customer_name,
        currency=n.currency,
        subtotal=n.subtotal,
        tax=n.tax,
        tax_rate=n.tax_rate,
        discount=n.discount,
        shipping=n.shipping,
        other_charges=n.other_charges,
        total=n.total,
        line_items=[LineView(li.position, li.description, li.quantity, li.unit_price, li.amount, li.tax) for li in n.line_items],
        field_evidence=n.field_evidence,
        field_confidence=n.field_confidence,
        ungrounded_fields=list(n.ungrounded_fields),
        ambiguous_fields=list(n.ambiguous_fields),
    )
