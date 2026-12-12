import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide", {
  variants: {
    tone: {
      neutral: "border-slate-200 bg-slate-50 text-slate-700",
      success: "border-forest-100 bg-forest-50 text-forest-700",
      info: "border-teal-100 bg-teal-50 text-teal-700",
      warning: "border-amber-100 bg-amber-50 text-amber-600",
      danger: "border-danger-100 bg-danger-50 text-danger-600",
      navy: "border-navy-100 bg-navy-50 text-navy-700",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}
export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
