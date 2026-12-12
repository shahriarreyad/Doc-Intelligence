"use client";

import Link from "next/link";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "@/lib/api";
import { formatDate, titleCase } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, ErrorState, Progress, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { StatusBadge, isActive } from "@/components/status";

const EVENTS = ["uploaded", "processing_started", "stage", "completed", "failed", "retry", "reprocess", "comparison", "correction", "review", "deleted"];

function Pager({ page, pages, onChange }: { page: number; pages: number; onChange: (p: number) => void }) {
  return (
    <div className="flex items-center justify-end gap-2 border-t px-4 py-2 text-xs text-muted-foreground">
      <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft /></Button>
      Page {page} of {pages}
      <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= pages} onClick={() => onChange(page + 1)}><ChevronRight /></Button>
    </div>
  );
}

export default function HistoryPage() {
  const [event, setEvent] = useState("");
  const [page, setPage] = useState(1);
  const [jobStatus, setJobStatus] = useState("");
  const [jobPage, setJobPage] = useState(1);
  const history = useQuery({ queryKey: ["history", event, page], queryFn: () => api.history({ event, page, page_size: 50 }), placeholderData: keepPreviousData });
  const jobs = useQuery({
    queryKey: ["jobs", jobStatus, jobPage],
    queryFn: () => api.jobs({ status: jobStatus, page: jobPage, page_size: 50 }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.items.some((j) => isActive(j.status)) ? 3000 : false),
  });

  return (
    <div>
      <PageHeader title="Processing History" description="Immutable audit trail of every processing, comparison, correction and review event, plus all processing jobs and retries." />
      <Tabs defaultValue="events">
        <TabsList><TabsTrigger value="events">Audit events</TabsTrigger><TabsTrigger value="jobs">Jobs</TabsTrigger></TabsList>
        <TabsContent value="events">
          <Card>
            <div className="flex items-center justify-between border-b p-3">
              <p className="text-sm font-semibold text-navy-900">{history.data?.total ?? 0} event(s)</p>
              <Select aria-label="Event type" value={event} onChange={(e) => { setEvent(e.target.value); setPage(1); }}>
                <option value="">All events</option>
                {EVENTS.map((e) => <option key={e} value={e}>{titleCase(e)}</option>)}
              </Select>
            </div>
            {history.isError ? <div className="p-4"><ErrorState error={history.error} /></div> : !history.data ? <Skeleton className="h-64" /> : history.data.items.length === 0 ? (
              <div className="p-4"><EmptyState title="No events" /></div>
            ) : (
              <Table>
                <THead><tr><TH>Time</TH><TH>Event</TH><TH>Document</TH><TH>Status</TH><TH>Message</TH></tr></THead>
                <TBody>
                  {history.data.items.map((h) => (
                    <TR key={h.id}>
                      <TD className="whitespace-nowrap text-xs text-muted-foreground">{formatDate(h.created_at, true)}</TD>
                      <TD className="font-mono text-xs">{h.event}</TD>
                      <TD className="max-w-[220px]"><Link href={`/documents/${h.document_id}`} className="block truncate text-xs font-medium text-navy-800 hover:text-teal-700">{h.filename ?? h.document_id.slice(0, 8)}</Link></TD>
                      <TD>{h.status ? <StatusBadge status={h.status} /> : null}</TD>
                      <TD className="max-w-[420px] text-xs">{h.message}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
            <Pager page={page} pages={Math.max(1, Math.ceil((history.data?.total ?? 0) / 50))} onChange={setPage} />
          </Card>
        </TabsContent>
        <TabsContent value="jobs">
          <Card>
            <div className="flex items-center justify-between border-b p-3">
              <p className="text-sm font-semibold text-navy-900">{jobs.data?.total ?? 0} job(s)</p>
              <Select aria-label="Job status" value={jobStatus} onChange={(e) => { setJobStatus(e.target.value); setJobPage(1); }}>
                <option value="">All statuses</option>
                {["QUEUED", "RUNNING", "COMPLETED", "FAILED", "RETRYING"].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
              </Select>
            </div>
            {jobs.isError ? <div className="p-4"><ErrorState error={jobs.error} /></div> : !jobs.data ? <Skeleton className="h-64" /> : jobs.data.items.length === 0 ? (
              <div className="p-4"><EmptyState title="No jobs" /></div>
            ) : (
              <Table>
                <THead><tr><TH>Created</TH><TH>Document</TH><TH>Status</TH><TH>Stage / progress</TH><TH className="text-right">Pages</TH><TH className="text-right">Attempt</TH><TH className="text-right">Peak mem.</TH><TH>Error</TH></tr></THead>
                <TBody>
                  {jobs.data.items.map((j) => (
                    <TR key={j.id}>
                      <TD className="whitespace-nowrap text-xs text-muted-foreground">{formatDate(j.created_at, true)}</TD>
                      <TD><Link href={`/documents/${j.document_id}`} className="font-mono text-xs text-navy-800 hover:text-teal-700">{j.document_id.slice(0, 8)}</Link></TD>
                      <TD><StatusBadge status={j.status} /></TD>
                      <TD className="w-48 text-xs"><p>{j.stage ?? "—"}</p><Progress value={j.progress} className="mt-1" /></TD>
                      <TD className="tabular text-right text-xs">{j.pages_done}{j.pages_total ? ` / ${j.pages_total}` : ""}</TD>
                      <TD className="tabular text-right text-xs">{j.attempt}</TD>
                      <TD className="tabular text-right text-xs">{j.peak_memory_mb ? `${j.peak_memory_mb.toFixed(0)} MB` : "—"}</TD>
                      <TD className="max-w-[260px] truncate text-xs text-danger-600" title={j.error ?? ""}>{j.error}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
            <Pager page={jobPage} pages={Math.max(1, Math.ceil((jobs.data?.total ?? 0) / 50))} onChange={setJobPage} />
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
