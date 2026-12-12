import { Badge } from "@/components/ui/badge";
import { cn, titleCase } from "@/lib/utils";

type Tone = "neutral" | "success" | "info" | "warning" | "danger" | "navy";

const TONES: Record<string, Tone> = {
  COMPLETED: "success", PASS: "success", MATCH: "success", APPROVED: "success", reconciled: "success", AUTO_ACCEPTED: "success",
  PROCESSING: "info", QUEUED: "info", PENDING: "neutral", RETRYING: "info",
  NEEDS_REVIEW: "warning", WARNING: "warning", FLAGGED: "warning", near_duplicate: "warning", duplicate: "warning",
  FAILED: "danger", FAIL: "danger", MISMATCH: "danger", REJECTED: "danger", conflict: "danger", discrepancy: "danger",
  CONFLICTED: "danger", MISSING: "neutral",
  NOT_COMPARABLE: "neutral", UNREVIEWED: "neutral", INFO: "neutral", ERROR: "danger",
};

const DOT: Record<Tone, string> = {
  success: "bg-brand-600", warning: "bg-warn-600", danger: "bg-danger-600", info: "bg-ink-500", neutral: "bg-ink-300", navy: "bg-ink-500",
};

export function toneOf(status: string | null | undefined): Tone {
  return (status && TONES[status]) || "neutral";
}

export function StatusBadge({ status, className }: { status: string | null | undefined; className?: string }) {
  if (!status) return <span className="text-xs text-ink-400">—</span>;
  const tone = toneOf(status);
  const pulsing = status === "PROCESSING" || status === "RETRYING";
  return (
    <Badge tone={tone} className={className}>
      <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", DOT[tone], pulsing && "animate-pulse")} />
      {titleCase(status)}
    </Badge>
  );
}

export function isActive(status: string | null | undefined) {
  return status === "PENDING" || status === "QUEUED" || status === "PROCESSING";
}

const TYPE_LABEL: Record<string, string> = { pdf: "PDF", image: "IMG", xlsx: "XLSX", xls: "XLS", csv: "CSV" };

export function TypeTag({ type }: { type: string }) {
  return (
    <span className="inline-flex h-5 min-w-[38px] items-center justify-center rounded border border-border bg-white px-1 font-mono text-[10px] font-medium text-ink-600">
      {TYPE_LABEL[type] ?? type.toUpperCase()}
    </span>
  );
}
