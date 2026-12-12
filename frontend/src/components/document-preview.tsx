"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Download, Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { api, fetchBlobUrl } from "@/lib/api";
import type { DocumentSummary, ExtractedText } from "@/lib/types";
import { locateEvidence, unionBox } from "@/lib/evidence";
import { Button } from "@/components/ui/button";
import { ErrorState, Skeleton } from "@/components/ui/misc";

export interface Highlight {
  field: string;
  label: string;
  page: number | null;
  /** strings to look for on the page, most specific first (raw value, then evidence line) */
  candidates: (string | null | undefined)[];
}

/**
 * Authenticated page preview (PDF pages / image frames) with page navigation and zoom.
 * When a field is selected, its word boxes (from OCR or the PDF text layer) are outlined.
 * Spreadsheets show the parsed sheet.
 */
export function DocumentPreview({
  doc, texts, page, onPageChange, highlight,
}: { doc: DocumentSummary; texts?: ExtractedText[]; page: number; onPageChange: (p: number) => void; highlight?: Highlight | null }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [zoom, setZoom] = useState(1);
  const pageCount = doc.page_count ?? texts?.length ?? 1;
  const visual = doc.file_type === "pdf" || doc.file_type === "image";

  useEffect(() => {
    if (!visual) return;
    let revoked: string | null = null;
    setUrl(null);
    setError(null);
    fetchBlobUrl(`/api/v1/documents/${doc.id}/pages/${page}/image`)
      .then((u) => {
        revoked = u;
        setUrl(u);
      })
      .catch(setError);
    return () => {
      if (revoked) URL.revokeObjectURL(revoked);
    };
  }, [doc.id, page, visual]);

  const words = useQuery({
    queryKey: ["words", doc.id, page],
    queryFn: () => api.pageWords(doc.id, page),
    enabled: visual && !!highlight,
    staleTime: 5 * 60_000,
    retry: false,
  });

  const box = useMemo(() => {
    if (!highlight || !words.data?.aligned) return null;
    return unionBox(locateEvidence(words.data.words, highlight.candidates));
  }, [highlight, words.data]);

  const download = async () => {
    const u = await fetchBlobUrl(`/api/v1/documents/${doc.id}/file`);
    const a = document.createElement("a");
    a.href = u;
    a.download = doc.filename;
    a.click();
    URL.revokeObjectURL(u);
  };

  let note: string | null = null;
  if (highlight && visual) {
    if (words.isLoading) note = null;
    else if (highlight.page && highlight.page !== page) note = `${highlight.label} is on page ${highlight.page}.`;
    else if (words.data && !words.data.aligned) note = "Word positions are unavailable for this rotated scan.";
    else if (words.data && words.data.words.length === 0) note = "No word positions were stored for this page.";
    else if (words.data && !box) note = `${highlight.label} could not be located on this page.`;
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-border px-2 py-1.5">
        <div className="flex items-center gap-0.5">
          <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
            <ChevronLeft />
          </Button>
          <span className="tabular min-w-[84px] text-center text-xs text-ink-700" data-testid="page-indicator">
            {doc.file_type.match(/xlsx|xls|csv/) ? "Sheet" : "Page"} {page} / {pageCount}
          </span>
          <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= pageCount} onClick={() => onPageChange(page + 1)}>
            <ChevronRight />
          </Button>
        </div>
        <div className="flex items-center gap-0.5">
          {visual ? (
            <>
              <Button variant="ghost" size="icon" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}><ZoomOut /></Button>
              <button className="tabular w-11 rounded text-center text-xs text-ink-700 hover:bg-ink-50" onClick={() => setZoom(1)} aria-label="Reset zoom">{Math.round(zoom * 100)}%</button>
              <Button variant="ghost" size="icon" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(3, z + 0.25))}><ZoomIn /></Button>
              <Button variant="ghost" size="icon" aria-label="Fit width" onClick={() => setZoom(1)}><Maximize2 /></Button>
            </>
          ) : null}
          <Button variant="ghost" size="icon" aria-label="Download original" onClick={download}><Download /></Button>
        </div>
      </div>
      {highlight && visual ? (
        <div className="flex items-center justify-between gap-2 border-b border-border bg-ink-50/60 px-3 py-1.5 text-xs">
          <span className="truncate text-ink-700">
            Showing <span className="font-medium text-ink-900">{highlight.label}</span>
            {note ? <span className="text-ink-500"> · {note}</span> : null}
          </span>
          {highlight.page && highlight.page !== page ? (
            <button className="shrink-0 font-medium text-brand-700 hover:underline" onClick={() => onPageChange(highlight.page!)}>Go to page {highlight.page}</button>
          ) : null}
        </div>
      ) : null}
      <div className="min-h-[420px] flex-1 overflow-auto bg-ink-50 p-4 scrollbar-thin">
        {visual ? (
          error ? (
            <ErrorState error={error} />
          ) : url ? (
            <div className="relative mx-auto" style={{ width: `${zoom * 100}%` }}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={url} alt={`${doc.filename} page ${page}`} className="block w-full max-w-none rounded border border-border bg-white" />
              {box ? (
                <div
                  data-testid="evidence-box"
                  aria-label={`${highlight?.label} location`}
                  className="pointer-events-none absolute rounded-sm border-2 border-brand-600 bg-brand-600/10"
                  style={{
                    left: `${box[0] * 100 - 0.4}%`, top: `${box[1] * 100 - 0.3}%`,
                    width: `${(box[2] - box[0]) * 100 + 0.8}%`, height: `${(box[3] - box[1]) * 100 + 0.6}%`,
                  }}
                />
              ) : null}
            </div>
          ) : (
            <Skeleton className="mx-auto h-[560px] w-full max-w-[440px]" />
          )
        ) : (
          <SheetView text={texts?.find((t) => t.page_number === page)} />
        )}
      </div>
    </div>
  );
}

function SheetView({ text }: { text?: ExtractedText }) {
  if (!text) return <Skeleton className="h-64 w-full" />;
  const lines = text.text.split("\n");
  const rows = lines.filter((l) => l.includes(" | ")).map((l) => l.split(" | "));
  const kv = lines.slice(1).filter((l) => !l.includes(" | ") && l.includes(": "));
  return (
    <div className="space-y-3 rounded border border-border bg-white p-3 text-xs">
      <p className="font-medium text-ink-900">{lines[0]}</p>
      {kv.length ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          {kv.map((l, i) => {
            const [k, ...v] = l.split(": ");
            return (
              <div key={i} className="contents">
                <dt className="text-ink-500">{k}</dt>
                <dd className="tabular font-medium">{v.join(": ")}</dd>
              </div>
            );
          })}
        </dl>
      ) : null}
      {rows.length ? (
        <table className="w-full border-collapse">
          <tbody>
            {rows.slice(0, 200).map((r, i) => (
              <tr key={i} className={i === 0 ? "bg-ink-50 font-medium" : "border-t border-border"}>
                {r.map((c, j) => (
                  <td key={j} className="tabular px-2 py-1">{c}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}
