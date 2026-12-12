import { AlertTriangle, CheckCircle2, Clock, Loader2, MinusCircle, ShieldAlert, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { titleCase } from "@/lib/utils";

type Tone = "neutral" | "success" | "info" | "warning" | "danger" | "navy";

const TONES: Record<string, Tone> = {
  COMPLETED: "success", PASS: "success", MATCH: "success", APPROVED: "success", reconciled: "success",
  PROCESSING: "info", QUEUED: "info", PENDING: "neutral", RETRYING: "info",
  NEEDS_REVIEW: "warning", WARNING: "warning", FLAGGED: "warning", near_duplicate: "warning", duplicate: "warning",
  FAILED: "danger", FAIL: "danger", MISMATCH: "danger", REJECTED: "danger", conflict: "danger", discrepancy: "danger",
  NOT_COMPARABLE: "neutral", UNREVIEWED: "neutral", INFO: "neutral", ERROR: "danger",
};

function icon(status: string) {
  switch (TONES[status]) {
    case "success": return <CheckCircle2 className="h-3 w-3" />;
    case "danger": return <XCircle className="h-3 w-3" />;
    case "warning": return status.includes("duplicate") ? <ShieldAlert className="h-3 w-3" /> : <AlertTriangle className="h-3 w-3" />;
    case "info": return status === "QUEUED" ? <Clock className="h-3 w-3" /> : <Loader2 className="h-3 w-3 animate-spin" />;
    default: return <MinusCircle className="h-3 w-3" />;
  }
}

export function StatusBadge({ status, className }: { status: string | null | undefined; className?: string }) {
  if (!status) return <span className="text-xs text-muted-foreground">—</span>;
  return (
    <Badge tone={TONES[status] ?? "neutral"} className={className}>
      {icon(status)}
      {titleCase(status)}
    </Badge>
  );
}

export function isActive(status: string | null | undefined) {
  return status === "PENDING" || status === "QUEUED" || status === "PROCESSING";
}
