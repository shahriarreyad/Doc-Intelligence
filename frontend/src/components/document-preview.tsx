"use client";

import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download, ZoomIn, ZoomOut } from "lucide-react";
import { fetchBlobUrl } from "@/lib/api";
import type { DocumentSummary, ExtractedText } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { ErrorState, Skeleton } from "@/components/ui/misc";

/** Authenticated page preview (PDF pages / image frames) with page navigation. Spreadsheets show parsed sheets. */
export function DocumentPreview({
  doc, texts, page, onPageChange,
}: { doc: DocumentSummary; texts?: ExtractedText[]; page: number; onPageChange: (p: number) => void }) {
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

  const download = async () => {
    const u = await fetchBlobUrl(`/api/v1/documents/${doc.id}/file`);
    const a = document.createElement("a");
    a.href = u;
    a.download = doc.filename;
    a.click();
    URL.revokeObjectURL(u);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between gap-2 border-b px-3 py-2">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
            <ChevronLeft />
          </Button>
          <span className="tabular text-xs text-muted-foreground" data-testid="page-indicator">
            {doc.file_type.match(/xlsx|xls|csv/) ? "Sheet" : "Page"} {page} / {pageCount}
          </span>
          <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= pageCount} onClick={() => onPageChange(page + 1)}>
            <ChevronRight />
          </Button>
        </div>
        <div className="flex items-center gap-1">
          {visual ? (
            <>
              <Button variant="ghost" size="icon" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}><ZoomOut /></Button>
              <span className="tabular w-10 text-center text-xs text-muted-foreground">{Math.round(zoom * 100)}%</span>
              <Button variant="ghost" size="icon" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(3, z + 0.25))}><ZoomIn /></Button>
            </>
          ) : null}
          <Button variant="ghost" size="icon" aria-label="Download original" onClick={download}><Download /></Button>
        </div>
      </div>
      <div className="min-h-[420px] flex-1 overflow-auto bg-muted/50 p-4">
        {visual ? (
          error ? (
            <ErrorState error={error} />
          ) : url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={url} alt={`${doc.filename} page ${page}`} style={{ width: `${zoom * 100}%` }} className="mx-auto max-w-none rounded border bg-white shadow-card" />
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
    <div className="space-y-3 rounded border bg-white p-3 text-xs shadow-card">
      <p className="font-semibold text-navy-900">{lines[0]}</p>
      {kv.length ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          {kv.map((l, i) => {
            const [k, ...v] = l.split(": ");
            return (
              <div key={i} className="contents">
                <dt className="text-muted-foreground">{k}</dt>
                <dd className="font-medium tabular">{v.join(": ")}</dd>
              </div>
            );
          })}
        </dl>
      ) : null}
      {rows.length ? (
        <table className="w-full border-collapse">
          <tbody>
            {rows.slice(0, 200).map((r, i) => (
              <tr key={i} className={i === 0 ? "bg-muted font-semibold" : "border-t"}>
                {r.map((c, j) => (
                  <td key={j} className="px-2 py-1 tabular">{c}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}
