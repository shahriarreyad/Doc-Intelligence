"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Braces, FileText, GitCompareArrows, RotateCcw, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { FIELD_LABELS, cn, formatBytes, formatDate, formatMs, titleCase } from "@/lib/utils";
import { splitHighlight } from "@/lib/evidence";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, Progress, Skeleton } from "@/components/ui/misc";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DocumentPreview, type Highlight } from "@/components/document-preview";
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
  const [selectedField, setSelectedField] = useState<string | null>(null);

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
  const ev = selectedField ? invoice?.field_evidence?.[selectedField] : undefined;
  const highlight: Highlight | null = selectedField && invoice ? {
    field: selectedField,
    label: FIELD_LABELS[selectedField] ?? selectedField,
    page: ev?.page ?? null,
    candidates: [ev?.raw, (invoice as unknown as Record<string, string | null>)[selectedField], ev?.text],
  } : null;
  const selectField = (f: string | null) => {
    setSelectedField(f);
    const p = f ? invoice?.field_evidence?.[f]?.page : null;
    if (p && p !== page) setPage(p);
  };
  const statusCounts = Object.values(invoice?.quality?.field_status ?? {}).reduce<Record<string, number>>((acc, s) => {
    acc[s.status] = (acc[s.status] ?? 0) + 1;
    return acc;
  }, {});
  const textMark = pageText && highlight ? splitHighlight(pageText.text, ev?.text) ?? splitHighlight(pageText.text, ev?.raw) : null;
  const warnings = [...((doc.metadata?.warnings as string[]) ?? []), ...((doc.metadata?.extraction_warnings as string[]) ?? [])];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <Link href="/documents" className="mb-1 inline-flex items-center gap-1 text-xs text-ink-500 hover:text-ink-900"><ArrowLeft className="h-3 w-3" /> Document Library</Link>
          <h1 className="truncate text-lg font-semibold text-ink-900" title={doc.filename}>{doc.filename}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-500">
            <StatusBadge status={doc.status} />
            {doc.review_status !== "UNREVIEWED" ? <StatusBadge status={doc.review_status} /> : null}
            <span>{doc.file_type.toUpperCase()} · {formatBytes(doc.size_bytes)}</span>
            {doc.page_count ? <span className="tabular">{doc.page_count} page{doc.page_count === 1 ? "" : "s"}</span> : null}
            {doc.is_scanned ? <span>Scanned (OCR)</span> : null}
            {doc.document_class ? <span>Class: {titleCase(doc.document_class)}</span> : null}
            {doc.processing_mode ? <span className="font-mono">{doc.processing_mode}</span> : null}
            {doc.processing_ms ? <span className="tabular">{formatMs(doc.processing_ms)}</span> : null}
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button variant="outline" size="sm" asChild><Link href={`/documents/${id}/text`}><FileText /> OCR text</Link></Button>
          <Button variant="outline" size="sm" asChild><Link href={`/documents/${id}/extraction`}><Braces /> JSON</Link></Button>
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
        <div role="alert" className="mb-4 flex items-center gap-2 rounded-md border border-warn-100 bg-warn-50 px-3 py-2 text-xs text-warn-700">
          <AlertTriangle className="h-4 w-4" /> Possible duplicate of <Link className="font-semibold underline" href={`/documents/${doc.duplicate_of_id}`}>an earlier document</Link>. Review before approving.
        </div>
      ) : null}
      {doc.status === "FAILED" ? (
        <div role="alert" className="mb-4 rounded-md border border-danger-100 bg-danger-50 px-3 py-2 text-xs text-danger-700">
          <p className="font-semibold">Processing failed (attempt {job?.attempt})</p>
          <p className="mt-0.5 font-mono">{doc.error_message}</p>
        </div>
      ) : null}
      {active && job ? (
        <Card className="mb-4 p-4">
          <div className="flex items-center justify-between text-xs"><span className="font-medium">{titleCase(job.stage ?? job.status)}</span><span className="tabular">{Math.round(job.progress)}%</span></div>
          <Progress value={job.progress} className="mt-2" />
          {job.pages_total ? <p className="mt-1 text-2xs text-muted-foreground">{job.pages_done} / {job.pages_total} pages</p> : null}
        </Card>
      ) : null}

      <div className="grid items-start gap-4 xl:grid-cols-2">
        {/* left: original, OCR text, evidence */}
        <Card className="flex min-h-[640px] flex-col overflow-hidden xl:sticky xl:top-4 xl:max-h-[calc(100vh-2rem)]">
          <Tabs value={leftTab} onValueChange={setLeftTab} className="flex flex-1 flex-col">
            <div className="px-3">
              <TabsList>
                <TabsTrigger value="preview">Original</TabsTrigger>
                <TabsTrigger value="text">Extracted text</TabsTrigger>
              </TabsList>
            </div>
            <TabsContent value="preview" className="mt-0 flex min-h-0 flex-1 flex-col">
              <DocumentPreview doc={doc} texts={texts.data} page={page} onPageChange={setPage} highlight={highlight} />
            </TabsContent>
            <TabsContent value="text" className="mt-0 flex min-h-0 flex-1 flex-col p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-500">
                <span>Page {page} · <span className="font-mono">{pageText?.source ?? "—"}</span></span>
                {pageText?.ocr_confidence ? <span className="tabular">OCR confidence {pageText.ocr_confidence.toFixed(1)}</span> : null}
              </div>
              {pageText?.error ? <p className="mb-2 text-xs text-danger-600">{pageText.error}</p> : null}
              {highlight && !textMark ? <p className="mb-2 text-xs text-ink-500">Evidence for {highlight.label} is not on this page.</p> : null}
              <pre className="min-h-[400px] flex-1 overflow-auto whitespace-pre-wrap rounded-md border border-border bg-ink-50/50 p-3 font-mono text-2xs leading-relaxed text-ink-800 scrollbar-thin" data-testid="page-text">
                {textMark ? <>{textMark[0]}<mark className="rounded-sm bg-brand-100 text-ink-900">{textMark[1]}</mark>{textMark[2]}</> : (pageText?.text || "No text for this page.")}
              </pre>
            </TabsContent>
          </Tabs>
        </Card>

        {/* right: extraction, validation, comparisons, history */}
        <Card className="min-h-[640px]">
          <CardContent className="p-4 pt-0">
            {active ? <p className="py-20 text-center text-sm text-ink-500">Results appear when processing finishes.</p> : result.isError ? (
              <ErrorState error={result.error} onRetry={() => result.refetch()} />
            ) : !result.data ? <Skeleton className="h-96" /> : (
              <Tabs defaultValue="fields">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <TabsList>
                    <TabsTrigger value="fields">Fields</TabsTrigger>
                    <TabsTrigger value="validation">Validation <span className="tabular text-ink-400">{invoice ? invoice.validation_errors.length : 0}</span></TabsTrigger>
                    <TabsTrigger value="comparisons">Verification <span className="tabular text-ink-400">{result.data.comparisons.length}</span></TabsTrigger>
                    <TabsTrigger value="history">History</TabsTrigger>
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
                      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-ink-500">
                        <StatusBadge status={invoice.validation_status} />
                        <span className="font-mono text-ink-700">{invoice.extraction_method}{invoice.model_name ? ` · ${invoice.model_name}` : ""}</span>
                        {invoice.prompt_version ? <span>prompt {invoice.prompt_version}</span> : null}
                        {invoice.is_corrected ? <span className="font-medium text-brand-700">Corrected</span> : null}
                      </div>
                      {Object.keys(statusCounts).length ? (
                        <div className="mb-3 grid grid-cols-4 divide-x divide-border rounded-md border border-border text-center" data-testid="field-status-summary">
                          {(["AUTO_ACCEPTED", "NEEDS_REVIEW", "MISSING", "CONFLICTED"] as const).map((k) => (
                            <div key={k} className="px-2 py-2">
                              <p className={cn("tabular text-base font-semibold", k === "AUTO_ACCEPTED" ? "text-brand-700" : k === "NEEDS_REVIEW" ? "text-warn-700" : k === "CONFLICTED" ? "text-danger-700" : "text-ink-700")}>{statusCounts[k] ?? 0}</p>
                              <p className="text-2xs text-ink-500">{titleCase(k)}</p>
                            </div>
                          ))}
                        </div>
                      ) : null}
                      <p className="mb-3 text-2xs text-ink-500">Select a field to show where it was read in the document. Status comes from grounding, OCR confidence, rule score and validation results, not from model self-confidence.</p>
                      {warnings.length ? <ul className="mb-3 list-disc space-y-0.5 rounded-md bg-warn-50 py-2 pl-7 pr-3 text-2xs text-warn-800">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul> : null}
                      <InvoiceEditor documentId={id} invoice={invoice} selectedField={selectedField} onSelectField={selectField} />
                    </>
                  )}
                </TabsContent>

                <TabsContent value="validation">
                  {!invoice || invoice.validation_errors.length === 0 ? (
                    <p className="rounded-md bg-brand-50 p-3 text-[13px] text-brand-800">All deterministic checks passed{invoice?.quality?.total_composition ? ` (total = ${invoice.quality.total_composition})` : ""}.</p>
                  ) : (
                    <ul className="space-y-2">
                      {invoice.validation_errors.map((e) => (
                        <li key={e.id} className={cn("cursor-pointer rounded-md border border-border p-3 text-xs hover:border-ink-300", e.field && selectedField === e.field && "border-brand-600")} data-testid="validation-issue" onClick={() => e.field && selectField(e.field)}>
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-ink-900">{e.rule_id}</span>
                            <span className="flex gap-1"><StatusBadge status={e.severity} /><StatusBadge status={e.status} /></span>
                          </div>
                          <p className="mt-1 text-ink-800">{e.explanation}</p>
                          {(e.expected || e.actual) ? (
                            <p className="tabular mt-1 text-muted-foreground">field <b>{e.field}</b> · expected <b>{e.expected ?? "—"}</b> · actual <b>{e.actual ?? "—"}</b>{e.difference ? <> · difference <b className="text-danger-600">{e.difference}</b></> : null}</p>
                          ) : null}
                          {e.evidence ? <p className="mt-1 truncate italic text-muted-foreground">&ldquo;{e.evidence}&rdquo;</p> : null}
                        </li>
                      ))}
                    </ul>
                  )}
                  {invoice?.quality?.checks_run ? <p className="mt-3 text-2xs text-muted-foreground">Checks run: {invoice.quality.checks_run.join(", ")}</p> : null}
                </TabsContent>

                <TabsContent value="comparisons" className="space-y-4">
                  {result.data.comparisons.length === 0 ? (
                    <p className="text-sm text-muted-foreground">No related documents found yet. <Link className="font-semibold text-brand-700" href={`/verification?source=${id}`}>Compare manually</Link>.</p>
                  ) : result.data.comparisons.map((c) => (
                    <div key={c.id} className="space-y-2">
                      <div className="flex items-center justify-between gap-2"><ComparisonSummary comparison={c} /><Link href={`/verification/${c.id}`} className="text-xs font-semibold text-brand-700">Open</Link></div>
                      <ComparisonTable comparison={c} />
                    </div>
                  ))}
                </TabsContent>

                <TabsContent value="history">
                  <ol className="relative ml-1 space-y-3 border-l border-border pl-4">
                    {history.data?.map((h) => (
                      <li key={h.id} className="text-xs">
                        <span className="absolute -left-[5px] mt-1 h-2 w-2 rounded-full bg-ink-300" />
                        <p className="font-semibold text-ink-900">{titleCase(h.event)} {h.status ? <StatusBadge status={h.status} className="ml-1" /> : null}</p>
                        <p className="text-muted-foreground">{formatDate(h.created_at, true)}</p>
                        {h.message ? <p className="mt-0.5 font-mono text-2xs">{h.message}</p> : null}
                        {h.details && "changes" in h.details ? (
                          <ul className="mt-1 space-y-0.5">
                            {(h.details.changes as { field: string; old: string; new: string; action: string }[]).map((c, i) => (
                              <li key={i} className="font-mono text-2xs">{c.action}: {c.field ?? ""} {c.field ? <>“{c.old ?? "∅"}” → “{c.new ?? "∅"}”</> : null}</li>
                            ))}
                          </ul>
                        ) : null}
                      </li>
                    ))}
                  </ol>
                  <h4 className="mb-2 mt-6 text-xs font-semibold text-ink-900">Processing attempts</h4>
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
