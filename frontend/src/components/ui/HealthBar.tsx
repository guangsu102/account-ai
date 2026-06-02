import { cn, getHealthColor, getHealthBgColor } from "@/lib/utils";

interface HealthBarProps {
  score: number;
  showLabel?: boolean;
  size?: "sm" | "md";
  className?: string;
}

export function HealthBar({
  score,
  showLabel = true,
  size = "sm",
  className,
}: HealthBarProps) {
  const colorClass = getHealthColor(score);
  const bgClass = getHealthBgColor(score);

  return (
    <div className={cn("flex items-center gap-2", className)}>
      <div
        className={cn(
          "relative overflow-hidden rounded-full bg-muted",
          size === "sm" ? "h-2 w-20" : "h-2.5 w-32"
        )}
      >
        <div
          className={cn("h-full rounded-full transition-all duration-500", bgClass)}
          style={{ width: `${Math.max(0, Math.min(100, score))}%` }}
        />
      </div>
      {showLabel && (
        <span className={cn("text-xs font-medium tabular-nums", colorClass)}>
          {score}
        </span>
      )}
    </div>
  );
}
