import { cn } from "@/lib/utils";
import type { ReactNode } from "react";

interface StatCardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon?: ReactNode;
  trend?: { value: number; label: string };
  className?: string;
  accentColor?: "blue" | "emerald" | "amber" | "red" | "violet" | "cyan";
}

const accentMap = {
  blue: "border-l-blue-500 shadow-blue-500/5",
  emerald: "border-l-emerald-500 shadow-emerald-500/5",
  amber: "border-l-amber-500 shadow-amber-500/5",
  red: "border-l-red-500 shadow-red-500/5",
  violet: "border-l-violet-500 shadow-violet-500/5",
  cyan: "border-l-cyan-500 shadow-cyan-500/5",
};

const iconBgMap = {
  blue: "bg-blue-500/10 text-blue-600 dark:text-blue-400",
  emerald: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  amber: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  red: "bg-red-500/10 text-red-600 dark:text-red-400",
  violet: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
  cyan: "bg-cyan-500/10 text-cyan-600 dark:text-cyan-400",
};

export function StatCard({
  title,
  value,
  subtitle,
  icon,
  trend,
  className,
  accentColor = "blue",
}: StatCardProps) {
  return (
    <div
      className={cn(
        "group relative overflow-hidden rounded-xl border border-border bg-card p-5 shadow-sm transition-all duration-200 hover:shadow-md",
        accentMap[accentColor],
        className
      )}
    >
      {/* Background glow */}
      <div
        className={cn(
          "absolute -right-4 -top-4 h-20 w-20 rounded-full opacity-0 blur-3xl transition-opacity duration-300 group-hover:opacity-10",
          iconBgMap[accentColor].split(" ")[0]
        )}
      />

      <div className="flex items-start justify-between">
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            {title}
          </p>
          <p className="text-2xl font-bold tracking-tight text-foreground tabular-nums">
            {value}
          </p>
          {subtitle && (
            <p className="text-xs text-muted-foreground">{subtitle}</p>
          )}
          {trend && (
            <div
              className={cn(
                "mt-1 flex items-center gap-0.5 text-xs font-medium",
                trend.value >= 0 ? "text-emerald-500" : "text-red-500"
              )}
            >
              <span>
                {trend.value >= 0 ? "+" : ""}
                {trend.value}%
              </span>
              <span className="text-muted-foreground">{trend.label}</span>
            </div>
          )}
        </div>
        {icon && (
          <div
            className={cn(
              "flex h-10 w-10 items-center justify-center rounded-lg",
              iconBgMap[accentColor]
            )}
          >
            {icon}
          </div>
        )}
      </div>
    </div>
  );
}
