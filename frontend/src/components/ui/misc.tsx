import * as React from "react";
import { AlertTriangle, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

export const Skeleton = ({ className }: { className?: string }) => <div className={cn("animate-pulse rounded bg-ink-50", className)} />;

export function Progress({ value, className, tone = "accent" }: { value: number; className?: string; tone?: "accent" | "danger" | "forest" }) {
  const color = tone === "danger" ? "bg-danger-600" : "bg-brand-600";
  return (
    <div className={cn("h-1 w-full overflow-hidden rounded-full bg-ink-100", className)} role="progressbar" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn("h-full rounded-full transition-all", color)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("h-4 w-4 animate-spin text-ink-500", className)} aria-label="Loading" />;
}

export function EmptyState({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-ink-200 px-6 py-10 text-center">
      <p className="text-[13px] font-medium text-ink-900">{title}</p>
      {description ? <p className="max-w-md text-xs text-ink-500">{description}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : "Something went wrong";
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-danger-100 bg-danger-50 p-3 text-[13px] text-danger-700">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="flex-1">
        <p className="font-medium">Could not load data</p>
        <p className="mt-0.5 text-xs">{message}</p>
      </div>
      {onRetry ? (
        <button onClick={onRetry} className="text-xs font-medium underline">
          Retry
        </button>
      ) : null}
    </div>
  );
}

/** Small key figure used in dashboards and summaries. Values must come from real data. */
export function Stat({ label, value, hint, tone, testId }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "danger" | "warning" | "success"; testId?: string }) {
  const color = tone === "danger" ? "text-danger-600" : tone === "warning" ? "text-warn-700" : tone === "success" ? "text-brand-700" : "text-ink-900";
  return (
    <div data-testid={testId} className="min-w-0">
      <p className="truncate text-xs text-ink-500">{label}</p>
      <p className={cn("mt-1 text-xl font-semibold tabular", color)}>{value}</p>
      {hint ? <p className="mt-0.5 truncate text-xs text-ink-500">{hint}</p> : null}
    </div>
  );
}
