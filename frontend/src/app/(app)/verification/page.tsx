"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { GitCompareArrows } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, titleCase } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status";

const schema = z
  .object({ source_document_id: z.string().uuid("Choose a document"), target_document_id: z.string().uuid("Choose a document") })
  .refine((v) => v.source_document_id !== v.target_document_id, { message: "Choose two different documents", path: ["target_document_id"] });
type Form = z.infer<typeof schema>;

function Verification() {
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const { canEdit } = useAuth();
  const [status, setStatus] = useState("");
  const [ctype, setCtype] = useState("");
  const docs = useQuery({ queryKey: ["documents", "for-compare"], queryFn: () => api.documents({ page_size: 200, sort: "filename", order: "asc" }) });
  const list = useQuery({
    queryKey: ["comparisons", status, ctype],
    queryFn: () => api.comparisons({ status, comparison_type: ctype, page_size: 50 }),
    placeholderData: keepPreviousData,
  });
  const form = useForm<Form>({ resolver: zodResolver(schema), defaultValues: { source_document_id: params.get("source") ?? "", target_document_id: "" } });
  const compare = useMutation({
    mutationFn: api.compare,
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ["comparisons"] }); router.push(`/verification/${c.id}`); },
  });
  const usable = (docs.data?.items ?? []).filter((d) => d.status === "COMPLETED" || d.status === "NEEDS_REVIEW");

  return (
    <div>
      <PageHeader title="Cross-Document Verification" description="PDF vs PDF, PDF vs Excel and invoice vs receipt reconciliation. Related documents are compared automatically after processing; compare any pair manually here." />
      <Card className="mb-6">
        <CardHeader><CardTitle>New comparison</CardTitle><CardDescription>Pick two processed documents. Spreadsheet ledgers are matched by invoice number.</CardDescription></CardHeader>
        <CardContent>
          <form onSubmit={form.handleSubmit((v) => compare.mutate(v))} className="grid items-end gap-3 md:grid-cols-[1fr_1fr_auto]">
            {(["source_document_id", "target_document_id"] as const).map((name, i) => (
              <div key={name} className="space-y-1">
                <Label htmlFor={name}>{i === 0 ? "Original document" : "Comparison document"}</Label>
                <Select id={name} {...form.register(name)} className="w-full">
                  <option value="">Select…</option>
                  {usable.map((d) => <option key={d.id} value={d.id}>{d.filename}{d.invoice_number ? ` · ${d.invoice_number}` : ""}</option>)}
                </Select>
                {form.formState.errors[name] ? <p className="text-[11px] text-danger-600">{form.formState.errors[name]?.message}</p> : null}
              </div>
            ))}
            <Button type="submit" disabled={!canEdit || compare.isPending}><GitCompareArrows /> Compare</Button>
          </form>
          {compare.error ? <p className="mt-2 text-xs text-danger-600">{(compare.error as ApiError).message}</p> : null}
        </CardContent>
      </Card>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b p-3">
          <p className="text-sm font-semibold text-navy-900">{list.data?.total ?? 0} comparison(s)</p>
          <div className="flex gap-2">
            <Select aria-label="Comparison status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All results</option>
              {["MATCH", "MISMATCH", "NOT_COMPARABLE", "NEEDS_REVIEW"].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
            </Select>
            <Select aria-label="Comparison type" value={ctype} onChange={(e) => setCtype(e.target.value)}>
              <option value="">All types</option>
              {["pdf_pdf", "pdf_excel", "invoice_receipt", "excel_excel"].map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </div>
        </div>
        {list.isError ? <div className="p-4"><ErrorState error={list.error} /></div> : !list.data ? <Skeleton className="h-64" /> : list.data.items.length === 0 ? (
          <div className="p-4"><EmptyState title="No comparisons yet" description="Upload an invoice and its spreadsheet export, or a duplicate, and comparisons appear here automatically." /></div>
        ) : (
          <Table>
            <THead><tr><TH>Documents</TH><TH>Type</TH><TH>Result</TH><TH>Relationship</TH><TH>Differences</TH><TH>Review</TH><TH>Created</TH></tr></THead>
            <TBody>
              {list.data.items.map((c) => (
                <TR key={c.id} className="cursor-pointer" onClick={() => router.push(`/verification/${c.id}`)}>
                  <TD className="max-w-[300px] text-xs">
                    <Link href={`/verification/${c.id}`} className="block truncate font-medium text-navy-900 hover:text-teal-700">{c.source_filename}</Link>
                    <span className="block truncate text-muted-foreground">vs {c.target_filename}</span>
                  </TD>
                  <TD className="font-mono text-xs">{c.comparison_type}</TD>
                  <TD><StatusBadge status={c.status} /></TD>
                  <TD>{c.relationship_type ? <StatusBadge status={c.relationship_type} /> : "—"}</TD>
                  <TD className="text-xs">{(c.summary.differences ?? []).slice(0, 2).map((d) => <p key={d.field} className="tabular"><span className="font-medium">{d.field}</span> {d.difference ?? `${d.source} → ${d.target}`}</p>)}</TD>
                  <TD><StatusBadge status={c.review_status} /></TD>
                  <TD className="text-xs text-muted-foreground">{formatDate(c.created_at, true)}<br />{c.triggered_by}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
    </div>
  );
}

export default function VerificationPage() {
  return <Suspense><Verification /></Suspense>;
}
