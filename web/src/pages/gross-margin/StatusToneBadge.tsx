import type { ReactNode } from "react";
import { cn } from "cn";
import { Badge } from "#components/ui/badge";

export type StatusTone = "success" | "warning" | "info" | "neutral" | "danger";

const TONE_CLASS: Record<StatusTone, string> = {
  success:
    "border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  warning:
    "border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-400",
  info: "border-sky-500/25 bg-sky-500/10 text-sky-700 dark:text-sky-400",
  neutral: "border-border bg-muted text-muted-foreground",
  danger:
    "border-destructive/25 bg-destructive/10 text-destructive dark:text-red-400",
};

export function StatusToneBadge({
  tone = "neutral",
  className,
  children,
}: {
  readonly tone?: StatusTone;
  readonly className?: string;
  readonly children: ReactNode;
}) {
  return (
    <Badge
      variant="outline"
      className={cn("font-medium", TONE_CLASS[tone], className)}
    >
      {children}
    </Badge>
  );
}
