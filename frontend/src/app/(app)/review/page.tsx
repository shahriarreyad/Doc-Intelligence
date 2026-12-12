"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { api } from "@/lib/api";
import { cn, formatDate, formatMoney, titleCase } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status";
import { InvoiceEditor } from "@/components/invoice-editor";

export default function ReviewPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [includeResolved, setIncludeResolved] = useState(false);
  const [filter, setFilter] = useState("");
  const queue = useQuery({ queryKey: ["review", includeResolved], queryFn: () => api.reviewQueue({ page_size: 100, include_resolved: includeResolved }) });
  const items = (queue.data?.items ?? []).filter((i) => {
    const q = filter.trim().toLowerCase();
    return !q || [i.filename, i.invoice_number, i.supplier_name, ...i.issues.map((x) => x.rule_id)].some((v) => v?.toLowerCase().includes(q));
  });
  const current = items.find((i) => i.invoice_id === selected) ?? items[0];
  const result = useQuery({ queryKey: ["result", current?.document_id], queryFn: () => api.result(current!.document_id), enabled: !!current });
  const invoice = result.data?.invoices.find((i) => i.id === current?.invoice_id);
  const corrections = (result.data?.corrections ?? []).filter((c) => c.invoice_id === current?.invoice_id);
  const statusCounts = Object.values(invoice?.quality?.field_status ?? {}).reduce<Record<string, number>>((acc, s) => {
    acc[s.status] = (acc[s.status] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div>
      <PageHeader title="Manual Review" description="Records that failed validation, have values not found in the source, missing fields or conflicts with other documents. Every edit is audited and the original extraction is kept."
        actions={<label className="flex items-center gap-2 text-xs text-ink-700"><input type="checkbox" className="accent-brand-600" checked={includeResolved} onChange={(e) => setIncludeResolved(e.target.checked)} /> Include resolved records</label>} />
      {queue.isError ? <ErrorState error={queue.error} onRetry={() => queue.refetch()} /> : !queue.data ? <Skeleton className="h-96" /> : queue.data.items.length === 0 ? (
        <EmptyState title="Review queue is empty" description="Every processed record passed validation or has been approved." />
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
          <Card className="lg:sticky lg:top-4">
            <div className="border-b border-border p-2">
              <div className="relative">
                <Search className="absolute left-2.5 top-2 h-4 w-4 text-ink-400" />
                <Input aria-label="Filter review queue" placeholder="Filter by file, number, supplier or rule" value={filter} onChange={(e) => setFilter(e.target.value)} className="pl-8" />
              </div>
              <p className="mt-1.5 px-1 text-2xs text-ink-500"><span className="tabular">{items.length}</span> of <span className="tabular">{queue.data.total}</span> records</p>
            </div>
            <ul className="max-h-[calc(100vh-260px)] divide-y divide-border overflow-auto scrollbar-thin" aria-label="Review queue">
              {items.length === 0 ? <li className="px-4 py-6 text-center text-xs text-ink-500">No records match the filter.</li> : null}
              {items.map((i) => (
                <li key={i.invoice_id}>
                  <button onClick={() => setSelected(i.invoice_id)} aria-current={current?.invoice_id === i.invoice_id}
                    className={cn("w-full border-l-2 px-3 py-2.5 text-left text-xs transition-colors", current?.invoice_id === i.invoice_id ? "border-brand-600 bg-brand-50/50" : "border-transparent hover:bg-ink-50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[13px] font-medium text-ink-900">{i.filename}</span>
                      <StatusBadge status={i.validation_status} />
                    </div>
                    <p className="mt-0.5 truncate text-ink-500">{i.invoice_number ?? "no number"} · {i.supplier_name ?? "no supplier"} · <span className="tabular">{formatMoney(i.total, i.currency)}</span></p>
                    {i.issues.length ? <p className="mt-0.5 truncate text-2xs text-warn-700">{i.issues.map((x) => titleCase(x.rule_id)).join(", ")}</p> : null}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <div className="min-w-0 space-y-4">
            <Card>
              <CardContent className="p-4">
                {!current ? <p className="text-xs text-ink-500">Select a record.</p> : result.isError ? <ErrorState error={result.error} onRetry={() => result.refetch()} /> : !invoice ? <Skeleton className="h-96" /> : (
                  <>
                    <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <Link href={`/documents/${current.document_id}`} className="block truncate text-[14px] font-semibold text-ink-900 hover:text-brand-700">{current.filename}</Link>
                        <p className="text-xs text-ink-500">Open the inspector to see the original page with field locations.</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={invoice.validation_status} />
                        <StatusBadge status={invoice.review_status} />
                      </div>
                    </div>
                    {Object.keys(statusCounts).length ? (
                      <p className="mb-3 flex flex-wrap gap-x-4 text-xs text-ink-500">
                        {(["AUTO_ACCEPTED", "NEEDS_REVIEW", "MISSING", "CONFLICTED"] as const).map((k) => (
                          <span key={k}>{titleCase(k)} <span className="tabular text-ink-900">{statusCounts[k] ?? 0}</span></span>
                        ))}
                      </p>
                    ) : null}
                    {invoice.validation_errors.length ? (
                      <ul className="mb-4 divide-y divide-border rounded-md border border-border">
                        {invoice.validation_errors.map((e) => (
                          <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-2 px-3 py-2 text-xs">
                            <span><span className="font-medium text-ink-900">{titleCase(e.rule_id)}</span> <span className="text-ink-600">· {e.explanation}</span></span>
                            {e.difference ? <span className="tabular text-danger-700">difference {e.difference}</span> : null}
                          </li>
                        ))}
                      </ul>
                    ) : <p className="mb-4 rounded-md bg-brand-50 px-3 py-2 text-xs text-brand-800">No open validation issues.</p>}
                    <InvoiceEditor documentId={current.document_id} invoice={invoice} onSaved={() => { queue.refetch(); result.refetch(); }} />
                  </>
                )}
              </CardContent>
            </Card>
            {current && invoice ? (
              <Card>
                <CardHeader><CardTitle>Correction history</CardTitle></CardHeader>
                <CardContent>
                  {corrections.length === 0 ? <p className="text-xs text-ink-500">No corrections recorded for this record. The original extraction is unchanged.</p> : (
                    <ol className="divide-y divide-border" data-testid="correction-history">
                      {corrections.map((c) => (
                        <li key={c.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2 text-xs">
                          <span className="min-w-0">
                            <span className="font-medium text-ink-900">{c.field_path ? titleCase(c.field_path) : titleCase(c.action)}</span>
                            {c.field_path ? (
                              <span className="text-ink-600"> · <span className="tabular line-through decoration-ink-300">{c.old_value ?? "empty"}</span> → <span className="tabular text-ink-900">{c.new_value ?? "empty"}</span></span>
                            ) : null}
                            {c.reason ? <span className="block text-ink-500">“{c.reason}”</span> : null}
                          </span>
                          <span className="tabular shrink-0 text-ink-500">{formatDate(c.created_at, true)}</span>
                        </li>
                      ))}
                    </ol>
                  )}
                </CardContent>
              </Card>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
