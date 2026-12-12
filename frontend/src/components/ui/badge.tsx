import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1.5 whitespace-nowrap rounded px-1.5 py-0.5 text-2xs font-medium", {
  variants: {
    tone: {
      neutral: "bg-ink-50 text-ink-700",
      success: "bg-brand-50 text-brand-700",
      info: "bg-ink-50 text-ink-700",
      warning: "bg-warn-50 text-warn-700",
      danger: "bg-danger-50 text-danger-700",
      navy: "bg-ink-50 text-ink-800",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}
export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
