import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { Comparison, Invoice } from "@/lib/types";

export function renderWithClient(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>) };
}

export function makeInvoice(over: Partial<Invoice> = {}): Invoice {
  return {
    id: "11111111-1111-4111-8111-111111111111", document_id: "22222222-2222-4222-8222-222222222222", record_index: 0,
    document_class: "invoice", invoice_number: "INV-1001", invoice_date: "2025-03-14", supplier_name: "Acme Synthetic Ltd",
    customer_name: "Example Buyer GmbH", currency: "EUR", subtotal: "100.00", tax: "19.00", tax_rate: "19.00", discount: null,
    shipping: null, other_charges: null, total: "119.00", extraction_method: "heuristic-rules", model_name: null,
    prompt_version: null, extraction_version: "1.3.0", confidence: 0.9,
    field_evidence: { total: { text: "Total EUR 119.00", page: 1, raw: "119.00" } },
    field_confidence: { total: 0.95, invoice_number: 0.9 }, missing_fields: [],
    quality: { ungrounded_fields: ["customer_name"], ambiguous_fields: [], human_verified_fields: [] },
    llm_usage: null, validation_status: "PASS", requires_review: false, review_status: "PENDING", is_corrected: false,
    line_items: [{ id: "l1", position: 1, description: "Widget", quantity: "2", unit_price: "50.00", amount: "100.00", tax: null, source_page: 1, evidence: null }],
    validation_errors: [],
    ...over,
  } as Invoice;
}

export function makeComparison(over: Partial<Comparison> = {}): Comparison {
  return {
    id: "c1", comparison_type: "pdf_excel", source_document_id: "d1", target_document_id: "d2", source_invoice_id: "i1",
    target_invoice_id: "i2", status: "MISMATCH", relationship_type: "discrepancy", match_strategy: "invoice_number",
    similarity_score: null, requires_review: true, review_status: "PENDING", triggered_by: "auto",
    summary: { matched_fields: ["invoice_number", "currency"], mismatched_fields: ["total"], not_comparable_fields: [] },
    created_at: "2025-03-14T10:00:00Z",
    results: [
      { field: "invoice_number", status: "MATCH", source_value: "INV-1001", target_value: "INV-1001", difference: null, explanation: null },
      { field: "total", status: "MISMATCH", source_value: "119.00", target_value: "129.00", difference: "10.00", explanation: "Totals differ by 10.00" },
    ],
    source_filename: "invoice.pdf", target_filename: "export.xlsx",
    ...over,
  };
}
