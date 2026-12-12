"use client";

import Link from "next/link";
import { useCallback, useRef, useState } from "react";
import { useQueries, useQueryClient } from "@tanstack/react-query";
import { FileUp, RotateCcw, Trash2, UploadCloud, X } from "lucide-react";
import { api, ApiError, uploadFiles } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, formatBytes } from "@/lib/utils";
import { ACCEPTED, MAX_MB, validateFile } from "@/lib/upload";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/misc";
import { PageHeader } from "@/components/page-header";
import { StatusBadge, isActive } from "@/components/status";

type Entry = {
  key: string;
  file: File;
  state: "ready" | "invalid" | "uploading" | "accepted" | "rejected" | "error";
  message?: string;
  documentId?: string;
  jobId?: string;
  duplicateOf?: string | null;
};

export default function UploadPage() {
  const { canEdit } = useAuth();
  const qc = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);

  const addFiles = useCallback((files: FileList | File[]) => {
    const next = Array.from(files).map<Entry>((file) => {
      const err = validateFile(file);
      return { key: `${file.name}-${file.size}-${file.lastModified}-${Math.random()}`, file, state: err ? "invalid" : "ready", message: err ?? undefined };
    });
    setEntries((prev) => [...prev, ...next]);
  }, []);

  const send = async (targets: Entry[]) => {
    if (!targets.length) return;
    const keys = new Set(targets.map((t) => t.key));
    setEntries((prev) => prev.map((e) => (keys.has(e.key) ? { ...e, state: "uploading", message: undefined } : e)));
    setProgress(0);
    try {
      const res = await uploadFiles(targets.map((t) => t.file), setProgress);
      setEntries((prev) => {
        const copy = [...prev];
        targets.forEach((t, i) => {
          const item = res.items[i];
          const idx = copy.findIndex((e) => e.key === t.key);
          if (idx < 0 || !item) return;
          copy[idx] = item.accepted
            ? { ...copy[idx], state: "accepted", documentId: item.document_id ?? undefined, jobId: item.job_id ?? undefined, duplicateOf: item.duplicate_of }
            : { ...copy[idx], state: "rejected", message: item.error?.message ?? "Rejected" };
        });
        return copy;
      });
      qc.invalidateQueries({ queryKey: ["documents"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : "Upload failed";
      setEntries((prev) => prev.map((x) => (keys.has(x.key) ? { ...x, state: "error", message: msg } : x)));
    } finally {
      setProgress(null);
    }
  };

  const ready = entries.filter((e) => e.state === "ready");
  const accepted = entries.filter((e) => e.state === "accepted" && e.documentId);

  // poll processing status of accepted documents
  const statuses = useQueries({
    queries: accepted.map((e) => ({
      queryKey: ["document", e.documentId],
      queryFn: () => api.document(e.documentId!),
      refetchInterval: (q: { state: { data?: { status: string } } }) => (isActive(q.state.data?.status) || !q.state.data ? 1500 : false),
    })),
  });
  const statusById = new Map(statuses.map((s, i) => [accepted[i]?.documentId, s.data]));

  return (
    <div>
      <PageHeader title="Upload documents" description="PDF (digital or scanned), JPG, PNG, TIFF, XLSX, XLS and CSV. Each file is processed independently in the background." />
      {!canEdit ? <p className="mb-4 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-600">Your role is read-only. Uploading requires reviewer access.</p> : null}
      <div
        role="button"
        tabIndex={0}
        aria-label="Drop files here or click to browse"
        data-testid="dropzone"
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
        className={cn("flex cursor-pointer flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed bg-card px-6 py-14 text-center transition-colors",
          dragging ? "border-teal-500 bg-teal-50" : "border-input hover:border-teal-400")}
      >
        <span className="rounded-full bg-teal-50 p-3 text-teal-600"><UploadCloud className="h-6 w-6" /></span>
        <div>
          <p className="text-sm font-semibold text-navy-900">Drag and drop files, or click to browse</p>
          <p className="mt-1 text-xs text-muted-foreground">{ACCEPTED.join(" ")} · up to {MAX_MB} MB each · up to 50 files per batch</p>
        </div>
        <input ref={inputRef} type="file" multiple accept={ACCEPTED.join(",")} className="hidden" data-testid="file-input"
          onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
      </div>

      {entries.length > 0 ? (
        <Card className="mt-6">
          <CardContent className="p-0">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
              <p className="text-sm font-semibold text-navy-900">{entries.length} file(s)</p>
              <div className="flex gap-2">
                <Button variant="ghost" size="sm" onClick={() => setEntries([])}><Trash2 /> Clear list</Button>
                <Button size="sm" variant="accent" disabled={!ready.length || progress !== null || !canEdit} onClick={() => send(ready)}>
                  <FileUp /> Upload {ready.length || ""} file(s)
                </Button>
              </div>
            </div>
            {progress !== null ? <div className="px-4 py-2"><Progress value={progress} /><p className="mt-1 text-[11px] text-muted-foreground">Uploading {progress}%</p></div> : null}
            <ul className="divide-y" aria-label="Upload queue">
              {entries.map((e) => {
                const doc = e.documentId ? statusById.get(e.documentId) : undefined;
                const job = doc?.jobs?.[doc.jobs.length - 1];
                return (
                  <li key={e.key} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm" data-testid="upload-row">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-navy-900">{e.file.name}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {formatBytes(e.file.size)}
                        {e.message ? <span className="ml-2 text-danger-600">{e.message}</span> : null}
                        {e.duplicateOf ? <span className="ml-2 font-medium text-amber-600">Identical file already uploaded</span> : null}
                      </p>
                      {doc && isActive(doc.status) && job ? (
                        <div className="mt-1.5 max-w-xs"><Progress value={job.progress} /><p className="mt-0.5 text-[10px] text-muted-foreground">{job.stage ?? "queued"}</p></div>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2">
                      {e.state === "ready" ? <StatusBadge status="PENDING" /> : null}
                      {e.state === "invalid" || e.state === "rejected" ? <StatusBadge status="REJECTED" /> : null}
                      {e.state === "error" ? <StatusBadge status="FAILED" /> : null}
                      {e.state === "uploading" ? <StatusBadge status="PROCESSING" /> : null}
                      {e.state === "accepted" ? <StatusBadge status={doc?.status ?? "QUEUED"} /> : null}
                      {e.state === "error" ? (
                        <Button size="sm" variant="outline" onClick={() => send([e])} aria-label={`Retry ${e.file.name}`}><RotateCcw /> Retry</Button>
                      ) : null}
                      {doc && doc.status === "FAILED" ? (
                        <Button size="sm" variant="outline" onClick={async () => { await api.reprocess(doc.id); qc.invalidateQueries({ queryKey: ["document", doc.id] }); }}>
                          <RotateCcw /> Reprocess
                        </Button>
                      ) : null}
                      {e.documentId ? <Button size="sm" variant="link" asChild><Link href={`/documents/${e.documentId}`}>Open</Link></Button> : null}
                      {e.state !== "uploading" && e.state !== "accepted" ? (
                        <button aria-label={`Remove ${e.file.name}`} className="rounded p-1 text-muted-foreground hover:bg-muted" onClick={() => setEntries((p) => p.filter((x) => x.key !== e.key))}>
                          <X className="h-4 w-4" />
                        </button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
