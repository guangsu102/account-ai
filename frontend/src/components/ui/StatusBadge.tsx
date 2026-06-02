import { cn } from "@/lib/utils";

interface StatusBadgeProps {
  status: string;
  className?: string;
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors",
        getStatusClass(status),
        className
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full bg-current")} />
      {status}
    </span>
  );
}

function getStatusClass(status: string): string {
  const s = status.toUpperCase();
  if (["AVAILABLE", "SUCCESS", "COMPLETED", "ENABLED", "HEALTHY"].includes(s))
    return "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20";
  if (["PENDING", "REGISTERING", "IN_PROGRESS", "ASSIGNED"].includes(s))
    return "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20";
  if (["FAILED", "CRASHED", "BANNED", "DISABLED", "ERROR"].includes(s))
    return "bg-red-500/10 text-red-600 dark:text-red-400 border-red-500/20";
  if (["RATE_LIMITED", "RATE_LIMIT", "QUOTA_EXHAUSTED"].includes(s))
    return "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20";
  if (["DELIVERED", "ACTIVE", "RUNNING"].includes(s))
    return "bg-violet-500/10 text-violet-600 dark:text-violet-400 border-violet-500/20";
  return "bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-500/20";
}
