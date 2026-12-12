"use client";

import Link from "next/link";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { api } from "@/lib/api";
import { cn, formatBytes, formatDate, formatMoney, formatMs, titleCase } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { StatusBadge, TypeTag, isActive } from "@/components/status";

type SortKey = "created_at" | "filename" | "status" | "size_bytes" | "processing_ms";
export default function DocumentsPage() {
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [fileType, setFileType] = useState("");
  const [docClass, setDocClass] = useState("");
  const [sort, setSort] = useState<SortKey>("created_at");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [pageSize, setPageSize] = useState(25);

  const query = useQuery({
    queryKey: ["documents", { page, q, status, fileType, docClass, sort, order, pageSize }],
    queryFn: () => api.documents({ page, page_size: pageSize, q, status, file_type: fileType, document_class: docClass, sort, order }),
    placeholderData: keepPreviousData,
    refetchInterval: (qr) => (qr.state.data?.items.some((d) => isActive(d.status)) ? 3000 : false),
  });

  const reset = (fn: () => void) => { fn(); setPage(1); };
  const toggleSort = (key: SortKey) => reset(() => {
    if (sort === key) setOrder(order === "asc" ? "desc" : "asc");
    else { setSort(key); setOrder(key === "filename" ? "asc" : "desc"); }
  });
  const SortHead = ({ k, children, className }: { k: SortKey; children: React.ReactNode; className?: string }) => (
    <TH className={className} aria-sort={sort === k ? (order === "asc" ? "ascending" : "descending") : "none"}>
      <button onClick={() => toggleSort(k)} className={cn("inline-flex items-center gap-1 hover:text-ink-900", sort === k && "text-ink-900")}>
        {children}
        {sort === k ? (order === "asc" ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />) : null}
      </button>
    </TH>
  );

  const data = query.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;
  const filtered = Boolean(q || status || fileType || docClass);

  return (
    <div>
      <PageHeader title="Document Library" description="Every uploaded document with its processing and validation status."
        actions={<Button asChild><Link href="/upload">Upload</Link></Button>} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1 sm:max-w-sm">
          <Search className="absolute left-2.5 top-2 h-4 w-4 text-ink-400" />
          <Input aria-label="Filter documents" placeholder="Filename, invoice number or supplier" value={q} onChange={(e) => reset(() => setQ(e.target.value))} className="pl-8" />
        </div>
        <Select aria-label="Status filter" value={status} onChange={(e) => reset(() => setStatus(e.target.value))}>
          <option value="">All statuses</option>
          {["COMPLETED", "NEEDS_REVIEW", "FAILED", "PROCESSING", "QUEUED", "PENDING"].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
        </Select>
        <Select aria-label="File type filter" value={fileType} onChange={(e) => reset(() => setFileType(e.target.value))}>
          <option value="">All file types</option>
          {["pdf", "image", "xlsx", "xls", "csv"].map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}
        </Select>
        <Select aria-label="Document class filter" value={docClass} onChange={(e) => reset(() => setDocClass(e.target.value))}>
          <option value="">All classes</option>
          {["invoice", "receipt", "statement", "ledger", "unknown"].map((t) => <option key={t} value={t}>{titleCase(t)}</option>)}
        </Select>
        {filtered ? (
          <Button variant="ghost" size="sm" onClick={() => reset(() => { setQ(""); setStatus(""); setFileType(""); setDocClass(""); })}>Clear filters</Button>
        ) : null}
      </div>

      {query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : !data ? (
        <Skeleton className="h-96" />
      ) : data.items.length === 0 ? (
        <EmptyState title={filtered ? "No documents match these filters" : "No documents yet"}
          description={filtered ? "Change or clear the filters." : "Upload invoices, receipts or spreadsheets to start."}
          action={filtered ? undefined : <Button asChild><Link href="/upload">Upload documents</Link></Button>} />
      ) : (
        <Card className={cn(query.isFetching && "opacity-90")}>
          <Table>
            <THead>
              <tr>
                <SortHead k="filename" className="pl-4">Document</SortHead>
                <TH>Class</TH>
                <TH>Invoice no.</TH>
                <TH>Supplier</TH>
                <TH className="text-right">Total</TH>
                <SortHead k="status">Status</SortHead>
                <TH>Validation</TH>
                <SortHead k="processing_ms" className="text-right">Time</SortHead>
                <SortHead k="created_at" className="pr-4">Uploaded</SortHead>
              </tr>
            </THead>
            <TBody>
              {data.items.map((d) => (
                <TR key={d.id}>
                  <TD className="max-w-[300px] pl-4">
                    <div className="flex items-center gap-2.5">
                      <TypeTag type={d.file_type} />
                      <div className="min-w-0">
                        <Link href={`/documents/${d.id}`} className="block truncate font-medium text-ink-900 hover:text-brand-700">{d.filename}</Link>
                        <p className="truncate text-xs text-ink-500">
                          {formatBytes(d.size_bytes)}{d.page_count ? ` · ${d.page_count} p` : ""}{d.is_scanned ? " · scanned" : ""}
                          {d.duplicate_of_id ? <span className="text-warn-700"> · duplicate</span> : null}
                        </p>
                      </div>
                    </div>
                  </TD>
                  <TD className="text-xs text-ink-700">{d.document_class ? titleCase(d.document_class) : "—"}</TD>
                  <TD className="font-mono text-xs">{d.invoice_number ?? <span className="text-ink-400">—</span>}</TD>
                  <TD className="max-w-[180px] truncate text-xs">{d.supplier_name ?? <span className="text-ink-400">—</span>}</TD>
                  <TD className="tabular whitespace-nowrap text-right">{d.total ? formatMoney(d.total, d.currency) : <span className="text-ink-400">—</span>}</TD>
                  <TD><StatusBadge status={d.status} /></TD>
                  <TD>
                    <span className="flex items-center gap-1.5">
                      <StatusBadge status={d.validation_status} />
                      {d.issue_count ? <span className="tabular text-xs text-ink-500">{d.issue_count}</span> : null}
                    </span>
                  </TD>
                  <TD className="tabular text-right text-xs text-ink-700">{formatMs(d.processing_ms)}</TD>
                  <TD className="tabular whitespace-nowrap pr-4 text-xs text-ink-500">{formatDate(d.created_at, true)}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2 text-xs text-ink-500">
            <span className="tabular">
              {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, data.total)} of {data.total}
            </span>
            <span className="flex items-center gap-2">
              <Select aria-label="Rows per page" value={pageSize} onChange={(e) => reset(() => setPageSize(Number(e.target.value)))} className="h-7 text-xs">
                {[10, 25, 50, 100].map((n) => <option key={n} value={n}>{n} / page</option>)}
              </Select>
              <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
              <span className="tabular">Page {page} of {pages}</span>
              <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
            </span>
          </div>
        </Card>
      )}
    </div>
  );
}
