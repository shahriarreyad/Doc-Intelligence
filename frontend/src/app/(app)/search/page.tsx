"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Info, Search } from "lucide-react";
import { api } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status";

const money = z.string().regex(/^\d*(\.\d{0,2})?$/, "Number").optional();
const searchSchema = z
  .object({
    q: z.string().max(500).optional(),
    mode: z.enum(["keyword", "semantic"]),
    invoice_number: z.string().optional(),
    supplier: z.string().optional(),
    customer: z.string().optional(),
    date_from: z.string().optional(),
    date_to: z.string().optional(),
    min_total: money,
    max_total: money,
    currency: z.string().regex(/^([A-Za-z]{3})?$/, "3-letter code").optional(),
    file_type: z.string().optional(),
    status: z.string().optional(),
  })
  .refine((v) => !v.date_from || !v.date_to || v.date_from <= v.date_to, { message: "From must be before To", path: ["date_to"] });
type SearchForm = z.infer<typeof searchSchema>;

function highlight(text: string, q?: string) {
  if (!q) return text;
  const words = q.split(/\s+/).filter((w) => w.length > 2).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return text;
  const parts = text.split(new RegExp(`(${words.join("|")})`, "gi"));
  return parts.map((p, i) => (i % 2 ? <mark key={i} className="rounded bg-teal-100 px-0.5">{p}</mark> : p));
}

export default function SearchPage() {
  const [params, setParams] = useState<SearchForm | null>(null);
  const form = useForm<SearchForm>({ resolver: zodResolver(searchSchema), defaultValues: { mode: "keyword", q: "" } });
  const q = useQuery({
    queryKey: ["search", params],
    queryFn: () => api.search({ ...params!, currency: params?.currency?.toUpperCase(), page_size: 50 }),
    enabled: !!params,
  });
  const err = form.formState.errors;

  return (
    <div>
      <PageHeader title="Search" description="Keyword search over extracted text and fields, or semantic search over embedded page chunks, combined with structured filters." />
      <Card className="mb-4">
        <CardContent className="p-4">
          <form onSubmit={form.handleSubmit(setParams)} className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <Input aria-label="Search query" placeholder='e.g. "Northwind" or "invoices with tax mismatch from March"' {...form.register("q")} className="min-w-[280px] flex-1" />
              <Select aria-label="Search mode" {...form.register("mode")}>
                <option value="keyword">Keyword</option>
                <option value="semantic">Semantic</option>
              </Select>
              <Button type="submit"><Search /> Search</Button>
            </div>
            <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {([
                ["invoice_number", "Invoice number", "text"], ["supplier", "Supplier", "text"], ["customer", "Customer", "text"],
                ["date_from", "Date from", "date"], ["date_to", "Date to", "date"], ["currency", "Currency", "text"],
                ["min_total", "Min total", "text"], ["max_total", "Max total", "text"],
              ] as const).map(([name, label, type]) => (
                <div key={name} className="space-y-1">
                  <Label htmlFor={`f-${name}`}>{label}</Label>
                  <Input id={`f-${name}`} type={type} {...form.register(name)} />
                  {err[name] ? <p className="text-[11px] text-danger-600">{err[name]?.message}</p> : null}
                </div>
              ))}
              <div className="space-y-1">
                <Label htmlFor="f-file_type">File type</Label>
                <Select id="f-file_type" {...form.register("file_type")} className="w-full">
                  <option value="">Any</option>
                  {["pdf", "image", "xlsx", "xls", "csv"].map((t) => <option key={t} value={t}>{t}</option>)}
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="f-status">Status</Label>
                <Select id="f-status" {...form.register("status")} className="w-full">
                  <option value="">Any</option>
                  {["COMPLETED", "NEEDS_REVIEW", "FAILED", "PROCESSING"].map((t) => <option key={t} value={t}>{t}</option>)}
                </Select>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      {!params ? <EmptyState title="Search your documents" description="Enter a query or set filters, then press Search." /> :
        q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data ? <Skeleton className="h-64" /> : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span className="font-semibold text-navy-900">{q.data.total} result(s)</span>
              <span>· mode: {q.data.mode}</span>
              {q.data.model ? <span>· embeddings: {q.data.model}</span> : null}
            </div>
            {q.data.note || q.data.fallback_reason ? (
              <p className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {q.data.note ?? q.data.fallback_reason}
              </p>
            ) : null}
            {q.data.results.length === 0 ? <EmptyState title="No matches" description="Try a broader query or fewer filters." /> : q.data.results.map((r) => (
              <Card key={`${r.document_id}-${r.page_number ?? ""}`}>
                <CardContent className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <Link href={`/documents/${r.document_id}${r.page_number ? `?page=${r.page_number}` : ""}`} className="text-sm font-semibold text-navy-900 hover:text-teal-700">{r.filename}</Link>
                      <p className="text-xs text-muted-foreground">
                        {r.invoice?.invoice_number ?? "—"} · {r.invoice?.supplier_name ?? "unknown supplier"} · {formatDate(r.invoice?.invoice_date)} · {formatMoney(r.invoice?.total, r.invoice?.currency)}
                        {r.page_number ? ` · page ${r.page_number}` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="tabular text-[11px] text-muted-foreground">score {r.score.toFixed(3)}</span>
                      <StatusBadge status={r.status} />
                    </div>
                  </div>
                  {r.snippet ? <p className="mt-2 line-clamp-3 whitespace-pre-line rounded bg-muted/50 p-2 font-mono text-[11px] leading-relaxed">{highlight(r.snippet, params.q)}</p> : null}
                  {r.match.length ? <p className="mt-1 text-[11px] text-muted-foreground">matched: {r.match.join(", ")}</p> : null}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
    </div>
  );
}
