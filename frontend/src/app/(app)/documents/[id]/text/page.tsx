"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Copy, Search } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState, Skeleton } from "@/components/ui/misc";
import { DocumentPreview } from "@/components/document-preview";
import { cn } from "@/lib/utils";

function highlight(text: string, term: string) {
  if (!term) return text;
  const parts = text.split(new RegExp(`(${term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi"));
  return parts.map((p, i) => (p.toLowerCase() === term.toLowerCase() ? <mark key={i} className="rounded bg-brand-100 px-0.5">{p}</mark> : p));
}

export default function OcrTextPage() {
  const { id } = useParams<{ id: string }>();
  const [page, setPage] = useState(1);
  const [term, setTerm] = useState("");
  const doc = useQuery({ queryKey: ["document", id], queryFn: () => api.document(id) });
  const texts = useQuery({ queryKey: ["text", id], queryFn: () => api.text(id) });
  const current = texts.data?.find((t) => t.page_number === page);
  const hits = useMemo(() => (term ? (texts.data ?? []).filter((t) => t.text.toLowerCase().includes(term.toLowerCase())).map((t) => t.page_number) : []), [texts.data, term]);

  if (doc.isError || texts.isError) return <ErrorState error={doc.error ?? texts.error} />;
  if (!doc.data || !texts.data) return <Skeleton className="h-[600px]" />;

  return (
    <div>
      <Link href={`/documents/${id}`} className="mb-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-700"><ArrowLeft className="h-3 w-3" /> Back to inspector</Link>
      <h1 className="mb-4 text-lg font-semibold text-ink-900">OCR text viewer · {doc.data.filename}</h1>
      <div className="grid gap-4 lg:grid-cols-[180px_1fr_1fr]">
        <Card className="max-h-[720px] overflow-auto p-2">
          <div className="relative mb-2">
            <Search className="absolute left-2 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
            <Input aria-label="Find in text" value={term} onChange={(e) => setTerm(e.target.value)} placeholder="Find" className="h-8 pl-7 text-xs" />
          </div>
          <ul className="space-y-0.5 text-xs">
            {texts.data.map((t) => (
              <li key={t.page_number}>
                <button onClick={() => setPage(t.page_number)} className={cn("flex w-full items-center justify-between rounded px-2 py-1.5 text-left", page === t.page_number ? "bg-brand-50 font-medium text-brand-800" : "hover:bg-muted", hits.includes(t.page_number) && page !== t.page_number && "bg-brand-50")}>
                  <span>{t.sheet_name ?? `Page ${t.page_number}`}</span>
                  <span className={cn("text-[10px]", page === t.page_number ? "text-brand-300" : t.error ? "text-danger-600" : "text-muted-foreground")}>
                    {t.error ? "error" : t.ocr_confidence ? `${Math.round(t.ocr_confidence)}%` : t.source}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <Card className="overflow-hidden"><DocumentPreview doc={doc.data} texts={texts.data} page={page} onPageChange={setPage} /></Card>
        <Card className="flex flex-col p-4">
          <div className="mb-2 flex items-center justify-between text-xs text-muted-foreground">
            <span>Source <span className="font-mono">{current?.source}</span> · {current?.char_count ?? 0} chars{current?.ocr_confidence ? ` · confidence ${current.ocr_confidence.toFixed(1)}%` : ""}</span>
            <Button variant="ghost" size="sm" onClick={() => navigator.clipboard.writeText(current?.text ?? "")}><Copy /> Copy</Button>
          </div>
          {current?.error ? <p className="mb-2 rounded bg-danger-50 px-2 py-1 text-xs text-danger-600">{current.error}</p> : null}
          {current?.ocr_confidence && current.ocr_confidence < 60 ? <p className="mb-2 rounded bg-warn-50 px-2 py-1 text-xs text-warn-700">Low OCR confidence: verify values against the original.</p> : null}
          <pre className="flex-1 overflow-auto whitespace-pre-wrap rounded-md bg-muted/50 p-3 font-mono text-2xs leading-relaxed">{highlight(current?.text || "No text extracted for this page.", term)}</pre>
        </Card>
      </div>
    </div>
  );
}
