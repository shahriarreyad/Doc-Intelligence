"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Download } from "lucide-react";
import { api } from "@/lib/api";
import { FIELD_LABELS, formatMoney } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, Skeleton } from "@/components/ui/misc";
import { StatusBadge } from "@/components/status";

const MONEY = new Set(["subtotal", "discount", "shipping", "other_charges", "tax", "total"]);

export default function ExtractionResultsPage() {
  const { id } = useParams<{ id: string }>();
  const result = useQuery({ queryKey: ["result", id], queryFn: () => api.result(id) });
  if (result.isError) return <ErrorState error={result.error} onRetry={() => result.refetch()} />;
  if (!result.data) return <Skeleton className="h-[600px]" />;
  const { document: doc, invoices } = result.data;

  const download = () => {
    const blob = new Blob([JSON.stringify(result.data, null, 2)], { type: "application/json" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${doc.filename}.extraction.json` });
    a.click();
  };

  return (
    <div>
      <Link href={`/documents/${id}`} className="mb-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-teal-700"><ArrowLeft className="h-3 w-3" /> Back to inspector</Link>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-lg font-semibold text-navy-900">Extraction results · {doc.filename}</h1>
        <Button variant="outline" size="sm" onClick={download}><Download /> Download JSON</Button>
      </div>
      {invoices.length === 0 ? <p className="text-sm text-muted-foreground">No records extracted.</p> : invoices.map((inv) => (
        <div key={inv.id} className="mb-6 grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Record {inv.record_index + 1} <StatusBadge status={inv.validation_status} className="ml-2" /></CardTitle>
              <CardDescription>
                Method <span className="font-mono">{inv.extraction_method}</span>{inv.model_name ? <> · model <span className="font-mono">{inv.model_name}</span></> : null}
                {inv.prompt_version ? <> · prompt <span className="font-mono">{inv.prompt_version}</span></> : null} · version <span className="font-mono">{inv.extraction_version}</span>
                {inv.llm_usage ? <> · {inv.llm_usage.total_tokens} tokens · ${inv.llm_usage.estimated_cost_usd}</> : null}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <table className="w-full text-xs">
                <thead className="text-left text-[10px] uppercase text-muted-foreground"><tr><th className="py-1">Field</th><th>Value</th><th>Confidence</th><th>Evidence</th></tr></thead>
                <tbody className="divide-y">
                  {Object.keys(FIELD_LABELS).map((f) => {
                    const v = (inv as unknown as Record<string, string | null>)[f];
                    const ev = inv.field_evidence[f];
                    const missing = inv.missing_fields.includes(f);
                    const ungrounded = inv.quality.ungrounded_fields?.includes(f);
                    return (
                      <tr key={f} className={ungrounded ? "bg-amber-50/60" : ""}>
                        <td className="py-1.5 font-medium">{FIELD_LABELS[f]}</td>
                        <td className="tabular">{v === null ? <span className={missing ? "font-semibold text-danger-600" : "text-muted-foreground"}>{missing ? "missing" : "null"}</span> : MONEY.has(f) ? formatMoney(v) : v}</td>
                        <td className="tabular">{inv.field_confidence[f] !== undefined ? `${Math.round(inv.field_confidence[f] * 100)}%` : "—"}</td>
                        <td className="max-w-[220px] truncate text-muted-foreground" title={ev?.text ?? ""}>{ev?.text ?? ""}{ungrounded ? " (not found in source)" : ""}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <h4 className="mb-1 mt-4 text-xs font-semibold">Line items ({inv.line_items.length})</h4>
              <table className="w-full text-xs">
                <thead className="text-left text-[10px] uppercase text-muted-foreground"><tr><th>#</th><th>Description</th><th className="text-right">Qty</th><th className="text-right">Unit</th><th className="text-right">Amount</th><th>Page</th></tr></thead>
                <tbody className="divide-y">
                  {inv.line_items.map((li) => (
                    <tr key={li.id}><td className="py-1">{li.position}</td><td>{li.description}</td><td className="tabular text-right">{li.quantity}</td><td className="tabular text-right">{formatMoney(li.unit_price)}</td><td className="tabular text-right">{formatMoney(li.amount)}</td><td>{li.source_page ?? ""}</td></tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Structured JSON</CardTitle><CardDescription>Current values (after any human corrections)</CardDescription></CardHeader>
            <CardContent>
              <pre className="max-h-[640px] overflow-auto rounded-md bg-navy-950 p-3 font-mono text-[11px] text-teal-100">{JSON.stringify({
                invoice_number: inv.invoice_number, invoice_date: inv.invoice_date, supplier_name: inv.supplier_name, customer_name: inv.customer_name,
                currency: inv.currency, subtotal: inv.subtotal, discount: inv.discount, shipping: inv.shipping, tax_rate: inv.tax_rate, tax: inv.tax, total: inv.total,
                line_items: inv.line_items.map(({ description, quantity, unit_price, amount }) => ({ description, quantity, unit_price, amount })),
                missing_fields: inv.missing_fields, quality: inv.quality, requires_review: inv.requires_review, review_status: inv.review_status,
              }, null, 2)}</pre>
            </CardContent>
          </Card>
        </div>
      ))}
    </div>
  );
}
