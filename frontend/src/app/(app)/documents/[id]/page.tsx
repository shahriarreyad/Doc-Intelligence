"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Braces, FileText, GitCompareArrows, History, RotateCcw, ShieldCheck, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatBytes, formatDate, formatMs, titleCase } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, Progress, Skeleton } from "@/components/ui/misc";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DocumentPreview } from "@/components/document-preview";
import { InvoiceEditor } from "@/components/invoice-editor";
import { ComparisonSummary, ComparisonTable } from "@/components/comparison-view";
import { StatusBadge, isActive } from "@/components/status";
import { Select } from "@/components/ui/input";

export default function DocumentInspectorPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const { canEdit } = useAuth();
  const [page, setPage] = useState(1);
  const [record, setRecord] = useState(0);
  const [leftTab, setLeftTab] = useState("preview");

  const detail = useQuery({
    queryKey: ["document", id],
    queryFn: () => api.document(id),
    refetchInterval: (q) => (isActive(q.state.data?.status) ? 1500 : false),
  });
  const active = isActive(detail.data?.status);
  const result = useQuery({ queryKey: ["result", id], queryFn: () => api.result(id), enabled: !!detail.data && !active });
  const texts = useQuery({ queryKey: ["text", id], queryFn: () => api.text(id), enabled: !!detail.data && !active });
  const history = useQuery({ queryKey: ["history", id], queryFn: () => api.documentHistory(id), enabled: !!detail.data });

  const reprocess = useMutation({
    mutationFn: () => api.reprocess(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["document", id] }),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteDocument(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["documents"] }); router.push("/documents"); },
  });

  if (detail.isError) return <ErrorState error={detail.error} onRetry={() => detail.refetch()} />;
  if (!detail.data) return <Skeleton className="h-[600px]" />;
  const doc = detail.data;
  const job = doc.jobs[doc.jobs.length - 1];
  const invoices = result.data?.invoices ?? [];
  const invoice = invoices[record];
  const pageText = texts.data?.find((t) => t.page_number === page);
  const warnings = [...((doc.metadata?.warnings as string[]) ?? []), ...((doc.metadata?.extraction_warnings as string[]) ?? [])];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <Link href="/documents" className="mb-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-teal-700"><ArrowLeft className="h-3 w-3" /> Library</Link>
          <h1 className="truncate text-lg font-semibold text-navy-900" title={doc.filename}>{doc.filename}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <StatusBadge status={doc.status} />
            <StatusBadge status={doc.review_status} />
            <span>{doc.file_type.toUpperCase()} · {formatBytes(doc.size_bytes)}</span>
            {doc.page_count ? <span>{doc.page_count} page(s)</span> : null}
            {doc.is_scanned ? <span className="font-medium text-teal-700">scanned · OCR</span> : null}
            {doc.document_class ? <span>class: {doc.document_class}</span> : null}
            {doc.processing_mode ? <span className="font-mono">{doc.processing_mode}</span> : null}
            <span>{formatMs(doc.processing_ms)}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" asChild><Link href={`/documents/${id}/text`}><FileText /> OCR text</Link></Button>
          <Button variant="outline" size="sm" asChild><Link href={`/documents/${id}/extraction`}><Braces /> Extraction JSON</Link></Button>
          <Button variant="outline" size="sm" asChild><Link href={`/verification?source=${id}`}><GitCompareArrows /> Compare</Link></Button>
          {canEdit ? (
            <>
              <Button variant="outline" size="sm" disabled={active || reprocess.isPending} onClick={() => reprocess.mutate()}><RotateCcw /> Reprocess</Button>
              <Button variant="ghost" size="sm" aria-label="Delete document" onClick={() => confirm("Delete this document? It will be hidden but kept in the audit trail.") && remove.mutate()}><Trash2 /></Button>
            </>
          ) : null}
        </div>
      </div>
      {reprocess.error ? <p className="mb-3 text-xs text-danger-600">{(reprocess.error as ApiError).message}</p> : null}

      {doc.duplicate_of_id ? (
        <div role="alert" className="mb-4 flex items-center gap-2 rounded-md border border-amber-100 bg-amber-50 px-3 py-2 text-xs text-amber-600">
          <AlertTriangle className="h-4 w-4" /> Possible duplicate of <Link className="font-semibold underline" href={`/documents/${doc.duplicate_of_id}`}>an earlier document</Link>. Review before approving.
        </div>
      ) : null}
      {doc.status === "FAILED" ? (
        <div role="alert" className="mb-4 rounded-md border border-danger-100 bg-danger-50 px-3 py-2 text-xs text-danger-600">
          <p className="font-semibold">Processing failed (attempt {job?.attempt})</p>
          <p className="mt-0.5 font-mono">{doc.error_message}</p>
        </div>
      ) : null}
      {active && job ? (
        <Card className="mb-4 p-4">
          <div className="flex items-center justify-between text-xs"><span className="font-medium">{titleCase(job.stage ?? job.status)}</span><span className="tabular">{Math.round(job.progress)}%</span></div>
          <Progress value={job.progress} className="mt-2" />
          {job.pages_total ? <p className="mt-1 text-[11px] text-muted-foreground">{job.pages_done} / {job.pages_total} pages</p> : null}
        </Card>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-2">
        {/* left: original + OCR */}
        <Card className="flex min-h-[640px] flex-col overflow-hidden">
          <Tabs value={leftTab} onValueChange={setLeftTab} className="flex flex-1 flex-col">
            <div className="border-b px-3 pt-3">
              <TabsList>
                <TabsTrigger value="preview">Original</TabsTrigger>
                <TabsTrigger value="text">Extracted text</TabsTrigger>
              </TabsList>
            </div>
            <TabsContent value="preview" className="mt-0 flex-1">
              <DocumentPreview doc={doc} texts={texts.data} page={page} onPageChange={setPage} />
            </TabsContent>
            <TabsContent value="text" className="mt-0 flex-1 p-4">
              <div className="mb-2 flex items-center justify-between text-xs text-muted-foreground">
                <span>Page {page} · source <span className="font-mono">{pageText?.source ?? "—"}</span></span>
                {pageText?.ocr_confidence ? <span>OCR confidence {pageText.ocr_confidence.toFixed(1)}%</span> : null}
              </div>
              {pageText?.error ? <p className="mb-2 text-xs text-danger-600">{pageText.error}</p> : null}
              <pre className="max-h-[540px] overflow-auto whitespace-pre-wrap rounded-md bg-muted/50 p-3 font-mono text-[11px] leading-relaxed" data-testid="page-text">{pageText?.text || "No text for this page."}</pre>
            </TabsContent>
          </Tabs>
        </Card>

        {/* right: extraction, validation, comparisons, history */}
        <Card className="min-h-[640px]">
          <CardContent className="p-4">
            {active ? <p className="py-20 text-center text-sm text-muted-foreground">Results appear when processing finishes.</p> : result.isError ? (
              <ErrorState error={result.error} onRetry={() => result.refetch()} />
            ) : !result.data ? <Skeleton className="h-96" /> : (
              <Tabs defaultValue="fields">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <TabsList>
                    <TabsTrigger value="fields">Extraction</TabsTrigger>
                    <TabsTrigger value="validation"><ShieldCheck className="h-3 w-3" />Validation {invoice ? `(${invoice.validation_errors.length})` : ""}</TabsTrigger>
                    <TabsTrigger value="comparisons"><GitCompareArrows className="h-3 w-3" />Verification ({result.data.comparisons.length})</TabsTrigger>
                    <TabsTrigger value="history"><History className="h-3 w-3" />History</TabsTrigger>
                  </TabsList>
                  {invoices.length > 1 ? (
                    <Select aria-label="Record" value={record} onChange={(e) => setRecord(Number(e.target.value))}>
                      {invoices.map((inv, i) => <option key={inv.id} value={i}>Record {i + 1}: {inv.invoice_number ?? "?"}</option>)}
                    </Select>
                  ) : null}
                </div>

                <TabsContent value="fields">
                  {!invoice ? <p className="text-sm text-muted-foreground">No financial record was extracted from this document.</p> : (
                    <>
                      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                        <StatusBadge status={invoice.validation_status} />
                        <span className="rounded bg-muted px-1.5 py-0.5 font-mono">{invoice.extraction_method}{invoice.model_name ? ` · ${invoice.model_name}` : ""}</span>
                        {invoice.prompt_version ? <span className="text-muted-foreground">prompt {invoice.prompt_version}</span> : null}
                        {invoice.confidence !== null ? <span className="text-muted-foreground">avg confidence {Math.round(invoice.confidence * 100)}%</span> : null}
                        {invoice.is_corrected ? <span className="font-semibold text-forest-600">corrected</span> : null}
                      </div>
                      {warnings.length ? <ul className="mb-3 list-disc space-y-0.5 pl-5 text-[11px] text-amber-600">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul> : null}
                      <InvoiceEditor documentId={id} invoice={invoice} />
                    </>
                  )}
                </TabsContent>

                <TabsContent value="validation">
                  {!invoice || invoice.validation_errors.length === 0 ? (
                    <p className="rounded-md bg-forest-50 p-3 text-sm text-forest-700">All deterministic checks passed{invoice?.quality?.total_composition ? ` (total = ${invoice.quality.total_composition})` : ""}.</p>
                  ) : (
                    <ul className="space-y-2">
                      {invoice.validation_errors.map((e) => (
                        <li key={e.id} className="rounded-md border p-3 text-xs" data-testid="validation-issue">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-navy-900">{e.rule_id}</span>
                            <span className="flex gap-1"><StatusBadge status={e.severity} /><StatusBadge status={e.status} /></span>
                          </div>
                          <p className="mt-1 text-navy-800">{e.explanation}</p>
                          {(e.expected || e.actual) ? (
                            <p className="tabular mt-1 text-muted-foreground">field <b>{e.field}</b> · expected <b>{e.expected ?? "—"}</b> · actual <b>{e.actual ?? "—"}</b>{e.difference ? <> · difference <b className="text-danger-600">{e.difference}</b></> : null}</p>
                          ) : null}
                          {e.evidence ? <p className="mt-1 truncate italic text-muted-foreground">&ldquo;{e.evidence}&rdquo;</p> : null}
                        </li>
                      ))}
                    </ul>
                  )}
                  {invoice?.quality?.checks_run ? <p className="mt-3 text-[11px] text-muted-foreground">Checks run: {invoice.quality.checks_run.join(", ")}</p> : null}
                </TabsContent>

                <TabsContent value="comparisons" className="space-y-4">
                  {result.data.comparisons.length === 0 ? (
                    <p className="text-sm text-muted-foreground">No related documents found yet. <Link className="font-semibold text-teal-700" href={`/verification?source=${id}`}>Compare manually</Link>.</p>
                  ) : result.data.comparisons.map((c) => (
                    <div key={c.id} className="space-y-2">
                      <div className="flex items-center justify-between gap-2"><ComparisonSummary comparison={c} /><Link href={`/verification/${c.id}`} className="text-xs font-semibold text-teal-700">Open</Link></div>
                      <ComparisonTable comparison={c} />
                    </div>
                  ))}
                </TabsContent>

                <TabsContent value="history">
                  <ol className="relative space-y-3 border-l pl-4">
                    {history.data?.map((h) => (
                      <li key={h.id} className="text-xs">
                        <span className="absolute -left-1.5 mt-1 h-3 w-3 rounded-full border-2 border-background bg-teal-500" />
                        <p className="font-semibold text-navy-900">{titleCase(h.event)} {h.status ? <StatusBadge status={h.status} className="ml-1" /> : null}</p>
                        <p className="text-muted-foreground">{formatDate(h.created_at, true)}</p>
                        {h.message ? <p className="mt-0.5 font-mono text-[11px]">{h.message}</p> : null}
                        {h.details && "changes" in h.details ? (
                          <ul className="mt-1 space-y-0.5">
                            {(h.details.changes as { field: string; old: string; new: string; action: string }[]).map((c, i) => (
                              <li key={i} className="font-mono text-[11px]">{c.action}: {c.field ?? ""} {c.field ? <>“{c.old ?? "∅"}” → “{c.new ?? "∅"}”</> : null}</li>
                            ))}
                          </ul>
                        ) : null}
                      </li>
                    ))}
                  </ol>
                  <h4 className="mb-2 mt-6 text-xs font-semibold text-navy-900">Processing attempts</h4>
                  <ul className="space-y-1 text-xs">
                    {doc.jobs.map((j) => (
                      <li key={j.id} className="flex flex-wrap items-center gap-2">
                        <span className="font-mono">#{j.attempt}</span><StatusBadge status={j.status} />
                        <span className="text-muted-foreground">{j.job_type} · {formatDate(j.created_at, true)}{j.peak_memory_mb ? ` · peak ${j.peak_memory_mb} MB` : ""}</span>
                        {j.error ? <span className="truncate text-danger-600" title={j.error}>{j.error}</span> : null}
                      </li>
                    ))}
                  </ul>
                </TabsContent>
              </Tabs>
            )}
          </CardContent>
        </Card>
      </div>
      {result.data?.corrections.length ? (
        <Card className="mt-4">
          <CardHeader><CardTitle>Correction audit trail</CardTitle></CardHeader>
          <CardContent>
            <ul className="space-y-1 text-xs">
              {result.data.corrections.map((c) => (
                <li key={c.id} className="font-mono">{formatDate(c.created_at, true)} · {c.action} {c.field_path ?? ""} {c.field_path ? `“${c.old_value ?? "∅"}” → “${c.new_value ?? "∅"}”` : ""} {c.reason ? `(${c.reason})` : ""}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
