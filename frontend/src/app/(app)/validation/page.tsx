"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "@/lib/api";
import { cn, formatDate, titleCase } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status";

function ValidationCenter() {
  const params = useSearchParams();
  const [rule, setRule] = useState(params.get("rule_id") ?? "");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["validation", rule, status, page],
    queryFn: () => api.validationIssues({ rule_id: rule, status, page, page_size: 25 }),
    placeholderData: keepPreviousData,
  });
  const rules = Object.values(
    (q.data?.rules ?? []).reduce<Record<string, { rule_id: string; count: number; statuses: string[] }>>((acc, r) => {
      acc[r.rule_id] ??= { rule_id: r.rule_id, count: 0, statuses: [] };
      acc[r.rule_id].count += r.count;
      acc[r.rule_id].statuses.push(r.status);
      return acc;
    }, {}),
  ).sort((a, b) => b.count - a.count);
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / 25)) : 1;

  return (
    <div>
      <PageHeader title="Validation Center" description="Deterministic financial checks (Decimal arithmetic, configurable tolerance). Every issue carries expected, actual, difference and evidence." />
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data ? <Skeleton className="h-96" /> : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <Card>
            <CardHeader><CardTitle>Rules triggered</CardTitle></CardHeader>
            <CardContent className="space-y-1">
              <button onClick={() => { setRule(""); setPage(1); }} className={cn("flex w-full justify-between rounded px-2 py-1.5 text-xs", !rule ? "bg-brand-50 font-medium text-brand-800" : "hover:bg-muted")}>
                <span>All rules</span>
              </button>
              {rules.map((r) => (
                <button key={r.rule_id} onClick={() => { setRule(r.rule_id); setPage(1); }} className={cn("flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-xs", rule === r.rule_id ? "bg-brand-50 font-medium text-brand-800" : "hover:bg-muted")}>
                  <span className="font-mono">{r.rule_id}</span>
                  <span className="tabular font-semibold">{r.count}</span>
                </button>
              ))}
            </CardContent>
          </Card>
          <Card>
            <div className="flex items-center justify-between gap-2 border-b p-3">
              <p className="text-sm font-semibold text-ink-900">{q.data.total} issue(s){rule ? ` · ${titleCase(rule)}` : ""}</p>
              <Select aria-label="Issue status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
                <option value="">All outcomes</option>
                {["FAIL", "NEEDS_REVIEW", "WARNING", "NOT_COMPARABLE"].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
              </Select>
            </div>
            {q.data.items.length === 0 ? <div className="p-4"><EmptyState title="No validation issues" description="Processed documents passed all checks for this filter." /></div> : (
              <Table>
                <THead><tr><TH>Rule</TH><TH>Document</TH><TH>Field</TH><TH className="text-right">Expected</TH><TH className="text-right">Actual</TH><TH className="text-right">Diff.</TH><TH>Outcome</TH></tr></THead>
                <TBody>
                  {q.data.items.map((i) => (
                    <TR key={i.id}>
                      <TD><p className="font-mono text-xs font-semibold">{i.rule_id}</p><p className="max-w-[320px] text-2xs text-muted-foreground">{i.explanation}</p></TD>
                      <TD className="max-w-[200px]"><Link href={`/documents/${i.document_id}`} className="block truncate text-xs font-medium text-ink-800 hover:text-brand-700">{i.filename}</Link><span className="font-mono text-2xs text-muted-foreground">{i.invoice_number ?? ""}</span></TD>
                      <TD className="font-mono text-xs">{i.field ?? "—"}</TD>
                      <TD className="tabular text-right text-xs">{i.expected ?? "—"}</TD>
                      <TD className="tabular text-right text-xs">{i.actual ?? "—"}</TD>
                      <TD className="tabular text-right text-xs font-semibold text-danger-600">{i.difference ?? ""}</TD>
                      <TD><StatusBadge status={i.status} /><p className="mt-0.5 text-[10px] text-muted-foreground">{formatDate(i.created_at)}</p></TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
            <div className="flex items-center justify-end gap-2 border-t px-4 py-2 text-xs text-muted-foreground">
              <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
              Page {page} of {pages}
              <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

export default function ValidationPage() {
  return <Suspense><ValidationCenter /></Suspense>;
}
