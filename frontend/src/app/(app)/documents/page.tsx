"use client";

import Link from "next/link";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, FileSpreadsheet, FileText, Image as ImageIcon, Search } from "lucide-react";
import { api } from "@/lib/api";
import { formatBytes, formatDate, formatMoney, formatMs } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { StatusBadge, isActive } from "@/components/status";

const ICONS = { pdf: FileText, image: ImageIcon, xlsx: FileSpreadsheet, xls: FileSpreadsheet, csv: FileSpreadsheet };
type SortKey = "created_at" | "filename" | "status" | "size_bytes" | "processing_ms";

export default function DocumentsPage() {
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [fileType, setFileType] = useState("");
  const [sort, setSort] = useState<SortKey>("created_at");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const pageSize = 20;

  const query = useQuery({
    queryKey: ["documents", { page, q, status, fileType, sort, order }],
    queryFn: () => api.documents({ page, page_size: pageSize, q, status, file_type: fileType, sort, order }),
    placeholderData: keepPreviousData,
    refetchInterval: (qr) => (qr.state.data?.items.some((d) => isActive(d.status)) ? 3000 : false),
  });

  const toggleSort = (key: SortKey) => {
    if (sort === key) setOrder(order === "asc" ? "desc" : "asc");
    else { setSort(key); setOrder("desc"); }
    setPage(1);
  };
  const SortHead = ({ k, children, className }: { k: SortKey; children: React.ReactNode; className?: string }) => (
    <TH className={className}>
      <button onClick={() => toggleSort(k)} className="inline-flex items-center gap-1 uppercase">
        {children}
        {sort === k ? (order === "asc" ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />) : null}
      </button>
    </TH>
  );

  const data = query.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;

  return (
    <div>
      <PageHeader title="Document Library" description="All uploaded documents with their processing and validation status."
        actions={<Button asChild variant="accent"><Link href="/upload">Upload</Link></Button>} />
      <Card className="mb-4 flex flex-wrap items-center gap-2 p-3">
        <div className="relative min-w-[220px] flex-1">
          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input aria-label="Filter documents" placeholder="Filename, invoice number or supplier" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} className="pl-8" />
        </div>
        <Select aria-label="Status filter" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All statuses</option>
          {["COMPLETED", "NEEDS_REVIEW", "FAILED", "PROCESSING", "QUEUED", "PENDING"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
        </Select>
        <Select aria-label="File type filter" value={fileType} onChange={(e) => { setFileType(e.target.value); setPage(1); }}>
          <option value="">All types</option>
          {["pdf", "image", "xlsx", "xls", "csv"].map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}
        </Select>
      </Card>

      {query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : !data ? (
        <Skeleton className="h-96" />
      ) : data.items.length === 0 ? (
        <EmptyState title="No documents match" description="Adjust the filters or upload new documents." />
      ) : (
        <Card>
          <Table>
            <THead>
              <tr>
                <SortHead k="filename">Document</SortHead>
                <TH>Invoice</TH>
                <TH>Supplier</TH>
                <TH className="text-right">Total</TH>
                <SortHead k="status">Status</SortHead>
                <TH>Validation</TH>
                <SortHead k="processing_ms" className="text-right">Time</SortHead>
                <SortHead k="created_at">Uploaded</SortHead>
              </tr>
            </THead>
            <TBody>
              {data.items.map((d) => {
                const Icon = ICONS[d.file_type] ?? FileText;
                return (
                  <TR key={d.id}>
                    <TD className="max-w-[260px]">
                      <Link href={`/documents/${d.id}`} className="flex items-center gap-2 font-medium text-navy-900 hover:text-teal-700">
                        <Icon className="h-4 w-4 shrink-0 text-muted-foreground" />
                        <span className="truncate">{d.filename}</span>
                      </Link>
                      <p className="ml-6 text-[11px] text-muted-foreground">
                        {d.file_type.toUpperCase()} · {formatBytes(d.size_bytes)}{d.page_count ? ` · ${d.page_count}p` : ""}{d.is_scanned ? " · scanned" : ""}
                        {d.duplicate_of_id ? <span className="ml-1 font-semibold text-amber-600">· duplicate</span> : null}
                      </p>
                    </TD>
                    <TD className="font-mono text-xs">{d.invoice_number ?? "—"}</TD>
                    <TD className="max-w-[180px] truncate text-xs">{d.supplier_name ?? "—"}</TD>
                    <TD className="tabular text-right text-xs">{formatMoney(d.total, d.currency)}</TD>
                    <TD><StatusBadge status={d.status} /></TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <StatusBadge status={d.validation_status} />
                        {d.issue_count ? <span className="text-[11px] text-muted-foreground">{d.issue_count} issue(s)</span> : null}
                      </span>
                    </TD>
                    <TD className="tabular text-right text-xs">{formatMs(d.processing_ms)}</TD>
                    <TD className="text-xs text-muted-foreground">{formatDate(d.created_at, true)}</TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
          <div className="flex items-center justify-between border-t px-4 py-2 text-xs text-muted-foreground">
            <span>{data.total} document(s)</span>
            <span className="flex items-center gap-2">
              <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>
              Page {page} of {pages}
              <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}><ChevronRight /></Button>
            </span>
          </div>
        </Card>
      )}
    </div>
  );
}
