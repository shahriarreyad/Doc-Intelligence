"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatMs, titleCase } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton, Stat } from "@/components/ui/misc";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/page-header";
import { StatusBadge, toneOf } from "@/components/status";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";

const BAR_TONE: Record<string, string> = { success: "bg-brand-600", warning: "bg-warn-600", danger: "bg-danger-600", info: "bg-ink-500", neutral: "bg-ink-300", navy: "bg-ink-500" };
const FILE_LABEL: Record<string, string> = { pdf: "PDF", image: "Image", xlsx: "XLSX", xls: "XLS", csv: "CSV" };

function pct(n: number, d: number) {
  return d ? `${((n / d) * 100).toFixed(1)}%` : "—";
}

export default function DashboardPage() {
  const overview = useQuery({ queryKey: ["overview"], queryFn: api.overview, refetchInterval: 10_000 });
  const recent = useQuery({ queryKey: ["documents", "recent"], queryFn: () => api.documents({ page_size: 8 }), refetchInterval: 10_000 });
  const issues = useQuery({ queryKey: ["validation", "recent"], queryFn: () => api.validationIssues({ page: 1, page_size: 6 }), refetchInterval: 30_000 });

  if (overview.isError) return <ErrorState error={overview.error} onRetry={() => overview.refetch()} />;
  const o = overview.data;
  const t = o?.totals;
  const finished = t ? t.completed + t.needs_review + t.failed : 0;

  return (
    <div>
      <PageHeader title="Dashboard" description="Live figures from the processing database."
        actions={<Button asChild><Link href="/upload">Upload documents</Link></Button>} />
      {!o || !t ? (
        <div className="space-y-4">
          <Skeleton className="h-24" />
          <div className="grid gap-4 lg:grid-cols-3"><Skeleton className="h-64 lg:col-span-2" /><Skeleton className="h-64" /></div>
        </div>
      ) : t.documents === 0 ? (
        <EmptyState title="No documents yet" description="Upload invoices, receipts or spreadsheets to see processing statistics here."
          action={<Button asChild><Link href="/upload">Upload your first documents</Link></Button>} />
      ) : (
        <div className="space-y-4">
          <Card>
            <CardContent className="grid grid-cols-2 gap-x-6 gap-y-5 p-4 sm:grid-cols-3 xl:grid-cols-6">
              <Stat testId="stat-total-documents" label="Total documents" value={t.documents} hint={`${t.pages.toLocaleString()} pages`} />
              <Stat label="Processed" value={t.completed} hint={`${pct(t.completed, t.documents)} of all`} tone="success" />
              <Stat label="Needs review" value={t.needs_review} hint={`${t.validation_issues} validation issues`} tone={t.needs_review ? "warning" : undefined} />
              <Stat label="Failed" value={t.failed} hint={`${t.retried_jobs} retried jobs`} tone={t.failed ? "danger" : undefined} />
              <Stat testId="stat-success-rate" label="Success rate" value={o.success_rate === null ? "—" : `${(o.success_rate * 100).toFixed(1)}%`}
                hint={`${finished} finished, ${t.processing} in progress`} />
              <Stat label="Median processing" value={formatMs(o.processing_time_ms.p50)}
                hint={o.processing_time_ms.samples ? `p95 ${formatMs(o.processing_time_ms.p95)} · n=${o.processing_time_ms.samples}` : "no completed jobs"} />
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader><CardTitle>Activity</CardTitle><CardDescription>Documents per upload day, last 14 days</CardDescription></CardHeader>
              <CardContent className="h-60">
                {o.daily.length === 0 ? <p className="text-xs text-ink-500">No uploads in the last 14 days.</p> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={o.daily.map((d) => ({ ...d, label: d.date.slice(5) }))} margin={{ left: -24, right: 4, top: 4 }}>
                      <CartesianGrid vertical={false} stroke="#E5E9E5" />
                      <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#737C75" }} tickLine={false} axisLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#737C75" }} tickLine={false} axisLine={false} />
                      <Tooltip cursor={{ fill: "#F1F3F0" }} contentStyle={{ fontSize: 12, borderRadius: 6, border: "1px solid #E5E9E5", boxShadow: "none" }} />
                      <Bar dataKey="completed" name="Processed / review" stackId="a" fill="#286747" maxBarSize={28} />
                      <Bar dataKey="failed" name="Failed" stackId="a" fill="#C74747" maxBarSize={28} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Pipeline status</CardTitle><CardDescription>All documents by current status</CardDescription></CardHeader>
              <CardContent className="space-y-3">
                {Object.entries(o.by_status).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                  <div key={k}>
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-ink-700">{titleCase(k)}</span>
                      <span className="tabular text-ink-900">{v} <span className="text-ink-400">· {pct(v, t.documents)}</span></span>
                    </div>
                    <div className="mt-1 h-1 rounded-full bg-ink-100">
                      <div className={`h-1 rounded-full ${BAR_TONE[toneOf(k)]}`} style={{ width: pct(v, t.documents) }} />
                    </div>
                  </div>
                ))}
                {Object.keys(o.by_file_type).length ? (
                  <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-3 text-xs text-ink-500">
                    {Object.entries(o.by_file_type).map(([k, v]) => <span key={k}>{FILE_LABEL[k] ?? k} <span className="tabular text-ink-900">{v}</span></span>)}
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader className="flex-row items-center justify-between">
                <CardTitle>Recent documents</CardTitle>
                <Link href="/documents" className="text-xs font-medium text-brand-700 hover:underline">View all</Link>
              </CardHeader>
              {recent.isError ? <CardContent><ErrorState error={recent.error} onRetry={() => recent.refetch()} /></CardContent> : !recent.data ? (
                <CardContent><Skeleton className="h-40" /></CardContent>
              ) : (
                <Table>
                  <THead><TR className="hover:bg-transparent"><TH className="pl-4">File</TH><TH>Status</TH><TH className="text-right">Total</TH><TH className="pr-4 text-right">Uploaded</TH></TR></THead>
                  <TBody>
                    {recent.data.items.map((d) => (
                      <TR key={d.id}>
                        <TD className="max-w-[280px] pl-4">
                          <Link href={`/documents/${d.id}`} className="block truncate font-medium text-ink-900 hover:text-brand-700">{d.filename}</Link>
                          <span className="text-xs text-ink-500">{FILE_LABEL[d.file_type] ?? d.file_type}{d.document_class ? ` · ${d.document_class}` : ""}{d.invoice_number ? ` · ${d.invoice_number}` : ""}</span>
                        </TD>
                        <TD><StatusBadge status={d.status} /></TD>
                        <TD className="tabular text-right">{d.total ? formatMoney(d.total, d.currency) : <span className="text-ink-400">—</span>}</TD>
                        <TD className="tabular whitespace-nowrap pr-4 text-right text-xs text-ink-500">{formatDate(d.created_at, true)}</TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </Card>
            <Card>
              <CardHeader className="flex-row items-center justify-between">
                <CardTitle>Recent validation issues</CardTitle>
                <Link href="/validation" className="text-xs font-medium text-brand-700 hover:underline">Open center</Link>
              </CardHeader>
              <CardContent>
                {issues.isError ? <p className="text-xs text-danger-600">Could not load issues.</p> : !issues.data ? <Skeleton className="h-40" /> :
                  issues.data.items.length === 0 ? <p className="text-xs text-ink-500">No validation issues recorded.</p> : (
                    <ul className="divide-y divide-border">
                      {issues.data.items.map((i) => (
                        <li key={i.id} className="py-2 first:pt-0">
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-[13px] font-medium text-ink-900">{titleCase(i.rule_id)}</span>
                            <StatusBadge status={i.status} />
                          </div>
                          <Link href={`/documents/${i.document_id}`} className="block truncate text-xs text-ink-500 hover:text-brand-700">
                            {i.filename}{i.difference ? ` · difference ${i.difference}` : ""}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader><CardTitle>Most frequent issues</CardTitle></CardHeader>
              <CardContent>
                {o.top_issues.length === 0 ? <p className="text-xs text-ink-500">No issues recorded.</p> : (
                  <ul className="space-y-2">
                    {o.top_issues.map((i) => (
                      <li key={i.rule_id} className="flex items-center justify-between text-[13px]">
                        <Link href={`/validation?rule_id=${i.rule_id}`} className="text-ink-800 hover:text-brand-700">{titleCase(i.rule_id)}</Link>
                        <span className="tabular text-ink-900">{i.count}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Extraction methods</CardTitle><CardDescription>How stored records were produced</CardDescription></CardHeader>
              <CardContent className="space-y-2 text-[13px]">
                {Object.keys(o.extraction_methods).length === 0 ? <p className="text-xs text-ink-500">No records yet.</p> : null}
                {Object.entries(o.extraction_methods).map(([m, n]) => (
                  <div key={m} className="flex justify-between gap-2"><span className="truncate font-mono text-xs text-ink-700">{m}</span><span className="tabular">{n}</span></div>
                ))}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Performance and configuration</CardTitle></CardHeader>
              <CardContent className="space-y-2 text-[13px]">
                <div className="flex justify-between"><span className="text-ink-500">Average processing</span><span className="tabular">{formatMs(o.processing_time_ms.avg)}</span></div>
                <div className="flex justify-between"><span className="text-ink-500">p95 processing</span><span className="tabular">{formatMs(o.processing_time_ms.p95)}</span></div>
                <div className="flex justify-between"><span className="text-ink-500">LLM provider</span><span>{o.config.llm_provider ?? "—"}{o.config.llm_model ? ` (${o.config.llm_model})` : ""}</span></div>
                <div className="flex justify-between"><span className="text-ink-500">Embeddings</span><span>{o.config.embedding_provider ?? "—"}</span></div>
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
