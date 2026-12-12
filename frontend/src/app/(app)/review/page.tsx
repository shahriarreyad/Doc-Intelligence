"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import { cn, formatMoney } from "@/lib/utils";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status";
import { InvoiceEditor } from "@/components/invoice-editor";

export default function ReviewPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [includeResolved, setIncludeResolved] = useState(false);
  const queue = useQuery({ queryKey: ["review", includeResolved], queryFn: () => api.reviewQueue({ page_size: 100, include_resolved: includeResolved }) });
  const current = queue.data?.items.find((i) => i.invoice_id === selected) ?? queue.data?.items[0];
  const result = useQuery({ queryKey: ["result", current?.document_id], queryFn: () => api.result(current!.document_id), enabled: !!current });
  const invoice = result.data?.invoices.find((i) => i.id === current?.invoice_id);

  return (
    <div>
      <PageHeader title="Manual Review Center" description="Records that failed validation, have ungrounded or missing values, or conflict with other documents. Edits are audited; the original extraction is preserved."
        actions={<label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={includeResolved} onChange={(e) => setIncludeResolved(e.target.checked)} /> Show all records</label>} />
      {queue.isError ? <ErrorState error={queue.error} onRetry={() => queue.refetch()} /> : !queue.data ? <Skeleton className="h-96" /> : queue.data.items.length === 0 ? (
        <EmptyState title="Review queue is empty" description="Every processed record passed validation or has been approved." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
          <Card className="max-h-[calc(100vh-180px)] overflow-auto">
            <ul className="divide-y" aria-label="Review queue">
              {queue.data.items.map((i) => (
                <li key={i.invoice_id}>
                  <button onClick={() => setSelected(i.invoice_id)} className={cn("w-full px-4 py-3 text-left text-xs transition-colors", current?.invoice_id === i.invoice_id ? "bg-teal-50" : "hover:bg-muted/50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-semibold text-navy-900">{i.filename}</span>
                      <StatusBadge status={i.validation_status} />
                    </div>
                    <p className="mt-0.5 text-muted-foreground">{i.invoice_number ?? "no number"} · {i.supplier_name ?? "no supplier"} · {formatMoney(i.total, i.currency)}</p>
                    <p className="mt-1 truncate text-[11px] text-amber-600">{i.issues.map((x) => x.rule_id).join(", ")}</p>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <CardContent className="p-4">
              {!current ? null : !invoice ? <Skeleton className="h-96" /> : (
                <>
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <Link href={`/documents/${current.document_id}`} className="text-sm font-semibold text-navy-900 hover:text-teal-700">{current.filename}</Link>
                      <p className="text-xs text-muted-foreground">Open the inspector to see the original side by side.</p>
                    </div>
                    <StatusBadge status={invoice.review_status} />
                  </div>
                  <ul className="mb-4 space-y-1">
                    {invoice.validation_errors.map((e) => (
                      <li key={e.id} className="rounded bg-muted/60 px-2 py-1 text-xs"><span className="font-mono font-semibold">{e.rule_id}</span> · {e.explanation}{e.difference ? <b className="text-danger-600"> ({e.difference})</b> : null}</li>
                    ))}
                    {invoice.validation_errors.length === 0 ? <li className="flex items-center gap-1 text-xs text-forest-600"><CheckCircle2 className="h-3 w-3" /> No open issues</li> : null}
                  </ul>
                  <InvoiceEditor documentId={current.document_id} invoice={invoice} onSaved={() => queue.refetch()} />
                </>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
