"use client";

import Link from "next/link";
import type { Comparison } from "@/lib/types";
import { cn, titleCase } from "@/lib/utils";
import { StatusBadge } from "@/components/status";

/** Field-by-field comparison table with monetary differences. */
export function ComparisonTable({ comparison }: { comparison: Comparison }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full text-xs" aria-label="Field comparison">
        <thead className="bg-muted/60 text-left text-[10px] uppercase tracking-wide text-muted-foreground">
          <tr>
            <th className="px-3 py-2">Field</th>
            <th className="px-3">
              <Link href={`/documents/${comparison.source_document_id}`} className="hover:text-teal-700">{comparison.source_filename ?? "Source"}</Link>
            </th>
            <th className="px-3">
              <Link href={`/documents/${comparison.target_document_id}`} className="hover:text-teal-700">{comparison.target_filename ?? "Target"}</Link>
            </th>
            <th className="px-3 text-right">Difference</th>
            <th className="px-3">Result</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {comparison.results.map((r) => (
            <tr key={r.field} className={cn(r.status === "MISMATCH" && "bg-danger-50/50")} data-testid={`cmp-${r.field}`}>
              <td className="px-3 py-2 font-medium text-navy-800">{titleCase(r.field.replace(/\./g, " "))}</td>
              <td className="tabular px-3">{r.source_value ?? <span className="text-muted-foreground">—</span>}</td>
              <td className="tabular px-3">{r.target_value ?? <span className="text-muted-foreground">—</span>}</td>
              <td className={cn("tabular px-3 text-right font-semibold", r.difference && "text-danger-600")}>{r.difference ?? ""}</td>
              <td className="px-3">
                <StatusBadge status={r.status} />
                {r.explanation && r.status !== "MATCH" ? <span className="ml-2 text-[10px] text-muted-foreground">{r.explanation}</span> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ComparisonSummary({ comparison }: { comparison: Comparison }) {
  const s = comparison.summary;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <StatusBadge status={comparison.status} />
      {comparison.relationship_type ? <StatusBadge status={comparison.relationship_type} /> : null}
      <span className="rounded bg-muted px-1.5 py-0.5 font-mono">{comparison.comparison_type}</span>
      <span className="text-muted-foreground">
        {s.matched_fields?.length ?? 0} matched · {s.mismatched_fields?.length ?? 0} mismatched · {s.not_comparable_fields?.length ?? 0} not comparable
      </span>
      {comparison.similarity_score !== null ? <span className="text-muted-foreground">text similarity {comparison.similarity_score.toFixed(0)}%</span> : null}
      <span className="text-muted-foreground">matched by {comparison.match_strategy}</span>
    </div>
  );
}
