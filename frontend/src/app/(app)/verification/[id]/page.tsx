"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, Flag, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState, Skeleton } from "@/components/ui/misc";
import { DocumentPreview } from "@/components/document-preview";
import { ComparisonSummary, ComparisonTable } from "@/components/comparison-view";

function Side({ id, label }: { id: string; label: string }) {
  const [page, setPage] = useState(1);
  const doc = useQuery({ queryKey: ["document", id], queryFn: () => api.document(id) });
  const texts = useQuery({ queryKey: ["text", id], queryFn: () => api.text(id) });
  return (
    <Card className="overflow-hidden">
      <div className="border-b px-3 py-2 text-xs"><span className="text-muted-foreground">{label}: </span>
        <Link href={`/documents/${id}`} className="font-semibold text-ink-900 hover:text-brand-700">{doc.data?.filename ?? "…"}</Link>
      </div>
      {doc.data ? <DocumentPreview doc={doc.data} texts={texts.data} page={page} onPageChange={setPage} /> : <Skeleton className="h-96" />}
    </Card>
  );
}

export default function ComparisonDetailPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const { canEdit } = useAuth();
  const [reason, setReason] = useState("");
  const q = useQuery({ queryKey: ["comparison", id], queryFn: () => api.comparison(id) });
  const review = useMutation({
    mutationFn: (action: "approve" | "reject" | "flag") => api.reviewComparison(id, action, reason || undefined),
    onSuccess: (c) => { qc.setQueryData(["comparison", id], c); qc.invalidateQueries({ queryKey: ["comparisons"] }); setReason(""); },
  });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-[600px]" />;
  const c = q.data;

  return (
    <div className="space-y-4">
      <div>
        <Link href="/verification" className="mb-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-700"><ArrowLeft className="h-3 w-3" /> Verification</Link>
        <h1 className="text-lg font-semibold text-ink-900">Comparison report</h1>
        <div className="mt-2"><ComparisonSummary comparison={c} /></div>
        {c.summary.notes?.length ? <ul className="mt-2 list-disc pl-5 text-xs text-muted-foreground">{c.summary.notes.map((n) => <li key={n}>{n}</li>)}</ul> : null}
      </div>
      <Card>
        <CardHeader><CardTitle>Field-by-field comparison</CardTitle></CardHeader>
        <CardContent>
          <ComparisonTable comparison={c} />
          {canEdit ? (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Input aria-label="Review note" placeholder="Review note (optional, audited)" value={reason} onChange={(e) => setReason(e.target.value)} className="max-w-sm" />
              <Button variant="secondary" disabled={review.isPending} onClick={() => review.mutate("approve")}><Check /> Accept result</Button>
              <Button variant="outline" disabled={review.isPending} onClick={() => review.mutate("flag")}><Flag /> Flag for follow-up</Button>
              <Button variant="destructive" disabled={review.isPending} onClick={() => review.mutate("reject")}><X /> Reject</Button>
              <span className="text-xs text-muted-foreground">Current review status: <b>{c.review_status}</b></span>
            </div>
          ) : null}
          {review.error ? <p className="mt-2 text-xs text-danger-600">{(review.error as ApiError).message}</p> : null}
        </CardContent>
      </Card>
      <div className="grid gap-4 xl:grid-cols-2">
        <Side id={c.source_document_id} label="Original" />
        <Side id={c.target_document_id} label="Comparison" />
      </div>
    </div>
  );
}
