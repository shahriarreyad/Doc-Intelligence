"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, CheckCircle2, Clock, FileStack, Gauge, Loader2, ShieldAlert, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { formatMs, titleCase } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status";

const STATUS_COLORS: Record<string, string> = {
  COMPLETED: "#1f6f50", NEEDS_REVIEW: "#d98a06", FAILED: "#d64545", PROCESSING: "#14b8a6", QUEUED: "#5eead4", PENDING: "#94a3b8",
};

function Stat({ label, value, icon: Icon, tone, hint }: { label: string; value: string | number; icon: React.ElementType; tone: string; hint?: string }) {
  return (
    <Card>
      <CardContent className="flex items-start justify-between p-4">
        <div>
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <p className="tabular mt-1 text-2xl font-semibold text-navy-900" data-testid={`stat-${label.toLowerCase().replace(/\s+/g, "-")}`}>{value}</p>
          {hint ? <p className="mt-0.5 text-[11px] text-muted-foreground">{hint}</p> : null}
        </div>
        <span className={`rounded-md p-2 ${tone}`}><Icon className="h-4 w-4" /></span>
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const overview = useQuery({ queryKey: ["overview"], queryFn: api.overview, refetchInterval: 10_000 });
  const recent = useQuery({ queryKey: ["documents", "recent"], queryFn: () => api.documents({ page_size: 6 }), refetchInterval: 10_000 });

  if (overview.isError) return <ErrorState error={overview.error} onRetry={() => overview.refetch()} />;
  const o = overview.data;
  const t = o?.totals;

  return (
    <div>
      <PageHeader title="Dashboard" description="Live statistics from the processing database."
        actions={<Button asChild variant="accent"><Link href="/upload">Upload documents</Link></Button>} />
      {!o ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>
      ) : t!.documents === 0 ? (
        <EmptyState title="No documents yet" description="Upload invoices, receipts or spreadsheets to see processing statistics here."
          action={<Button asChild><Link href="/upload">Upload your first documents</Link></Button>} />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Total documents" value={t!.documents} icon={FileStack} tone="bg-navy-50 text-navy-700" hint={`${t!.pages} pages`} />
            <Stat label="Completed" value={t!.completed} icon={CheckCircle2} tone="bg-forest-50 text-forest-600" />
            <Stat label="Review required" value={t!.needs_review} icon={AlertTriangle} tone="bg-amber-50 text-amber-600" />
            <Stat label="Failed" value={t!.failed} icon={XCircle} tone="bg-danger-50 text-danger-600" hint={`${t!.retried_jobs} retried jobs`} />
            <Stat label="Processing" value={t!.processing} icon={Loader2} tone="bg-teal-50 text-teal-700" />
            <Stat label="Avg processing time" value={formatMs(o.processing_time_ms.avg)} icon={Clock} tone="bg-navy-50 text-navy-700"
              hint={`p50 ${formatMs(o.processing_time_ms.p50)} · p95 ${formatMs(o.processing_time_ms.p95)}`} />
            <Stat label="Success rate" value={o.success_rate === null ? "—" : `${(o.success_rate * 100).toFixed(1)}%`} icon={Gauge} tone="bg-forest-50 text-forest-600" hint="finished without processing failure" />
            <Stat label="Validation issues" value={t!.validation_issues} icon={ShieldAlert} tone="bg-amber-50 text-amber-600" />
          </div>

          <div className="mt-6 grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader><CardTitle>Documents per day</CardTitle><CardDescription>Last 14 days, by upload date</CardDescription></CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={o.daily.map((d) => ({ ...d, label: d.date.slice(5) }))} margin={{ left: -20 }}>
                    <CartesianGrid vertical={false} stroke="#e5e7eb" />
                    <XAxis dataKey="label" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                    <Tooltip cursor={{ fill: "rgba(20,184,166,0.06)" }} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="completed" name="Completed / review" stackId="a" fill="#1f6f50" radius={[0, 0, 0, 0]} />
                    <Bar dataKey="failed" name="Failed" stackId="a" fill="#d64545" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Status breakdown</CardTitle><CardDescription>All documents</CardDescription></CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={Object.entries(o.by_status).map(([k, v]) => ({ name: titleCase(k), key: k, value: v }))} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85} paddingAngle={2}>
                      {Object.keys(o.by_status).map((k) => <Cell key={k} fill={STATUS_COLORS[k] ?? "#94a3b8"} />)}
                    </Pie>
                    <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                  </PieChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader><CardTitle>Top validation issues</CardTitle></CardHeader>
              <CardContent>
                {o.top_issues.length === 0 ? <p className="text-xs text-muted-foreground">No issues recorded.</p> : (
                  <ul className="space-y-2">
                    {o.top_issues.map((i) => (
                      <li key={i.rule_id} className="flex items-center justify-between text-xs">
                        <Link href={`/validation?rule_id=${i.rule_id}`} className="font-medium text-navy-800 hover:text-teal-700">{titleCase(i.rule_id)}</Link>
                        <span className="tabular rounded bg-muted px-1.5 py-0.5 font-semibold">{i.count}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>By file type</CardTitle></CardHeader>
              <CardContent className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={Object.entries(o.by_file_type).map(([k, v]) => ({ k: k.toUpperCase(), v }))} layout="vertical" margin={{ left: 0 }}>
                    <XAxis type="number" allowDecimals={false} hide />
                    <YAxis type="category" dataKey="k" width={48} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                    <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                    <Bar dataKey="v" name="Documents" fill="#14b8a6" radius={[0, 3, 3, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Processing mode</CardTitle><CardDescription>How records were extracted</CardDescription></CardHeader>
              <CardContent className="space-y-2 text-xs">
                {Object.entries(o.extraction_methods).map(([m, n]) => (
                  <div key={m} className="flex justify-between"><span className="font-mono">{m}</span><span className="tabular font-semibold">{n}</span></div>
                ))}
                <div className="mt-3 border-t pt-3 text-muted-foreground">
                  LLM provider: <span className="font-semibold text-navy-800">{o.config.llm_provider}</span>
                  {o.config.llm_model ? <> ({o.config.llm_model})</> : null} · Embeddings: <span className="font-semibold text-navy-800">{o.config.embedding_provider}</span>
                </div>
              </CardContent>
            </Card>
          </div>

          <Card className="mt-4">
            <CardHeader className="flex-row items-center justify-between">
              <CardTitle>Recent documents</CardTitle>
              <Link href="/documents" className="text-xs font-semibold text-teal-700 hover:underline">View all</Link>
            </CardHeader>
            <CardContent>
              <ul className="divide-y">
                {recent.data?.items.map((d) => (
                  <li key={d.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                    <Link href={`/documents/${d.id}`} className="truncate font-medium text-navy-800 hover:text-teal-700">{d.filename}</Link>
                    <span className="flex shrink-0 items-center gap-3 text-xs text-muted-foreground">
                      {d.invoice_number ?? ""}
                      <StatusBadge status={d.status} />
                    </span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
