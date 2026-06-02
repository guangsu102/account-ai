import { cn } from "@/lib/utils";

interface ProgressBarProps {
  value: number;
  max?: number;
  label?: string;
  showPercent?: boolean;
  color?: "blue" | "emerald" | "amber" | "red" | "violet";
  size?: "sm" | "md";
  className?: string;
}

const colorMap = {
  blue: "bg-blue-500",
  emerald: "bg-emerald-500",
  amber: "bg-amber-500",
  red: "bg-red-500",
  violet: "bg-violet-500",
};

export function ProgressBar({
  value,
  max = 100,
  label,
  showPercent = false,
  color = "blue",
  size = "sm",
  className,
}: ProgressBarProps) {
  const percent = Math.max(0, Math.min(100, (value / max) * 100));

  return (
    <div className={cn("space-y-1", className)}>
      {(label || showPercent) && (
        <div className="flex items-center justify-between text-xs">
          {label && <span className="text-muted-foreground">{label}</span>}
          {showPercent && (
            <span className="font-medium tabular-nums">{percent.toFixed(0)}%</span>
          )}
        </div>
      )}
      <div
        className={cn(
          "relative overflow-hidden rounded-full bg-muted",
          size === "sm" ? "h-1.5" : "h-2.5"
        )}
      >
        <div
          className={cn("h-full rounded-full transition-all duration-700", colorMap[color])}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
