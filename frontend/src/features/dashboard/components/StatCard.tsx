import { ReactNode } from "react";
import { cn } from "@/lib/utils";

type Props = {
  label: string;
  value: ReactNode;
  hint?: string;
  trend?: { value: string; positive?: boolean };
  icon?: ReactNode;
  accent?: "blue" | "mint" | "rose" | "amber" | "violet";
  className?: string;
};

const accentMap: Record<NonNullable<Props["accent"]>, string> = {
  blue: "from-[oklch(0.95_0.04_220)] to-[oklch(0.92_0.06_200)]",
  mint: "from-[oklch(0.95_0.04_175)] to-[oklch(0.92_0.06_160)]",
  rose: "from-[oklch(0.96_0.03_15)] to-[oklch(0.94_0.05_25)]",
  amber: "from-[oklch(0.96_0.04_75)] to-[oklch(0.93_0.07_65)]",
  violet: "from-[oklch(0.95_0.04_295)] to-[oklch(0.93_0.06_280)]",
};

export function StatCard({ label, value, hint, trend, icon, accent = "blue", className }: Props) {
  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border border-border bg-card p-5 shadow-[var(--shadow-card)] transition-all hover:shadow-[var(--shadow-elevated)]",
        className,
      )}
    >
      <div
        className={cn(
          "absolute -right-8 -top-8 h-28 w-28 rounded-full bg-gradient-to-br opacity-60",
          accentMap[accent],
        )}
      />
      <div className="relative flex items-start justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            {label}
          </p>
          <p className="mt-2 font-display text-3xl font-semibold tracking-tight text-foreground">
            {value}
          </p>
          {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
        </div>
        {icon && (
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
            {icon}
          </div>
        )}
      </div>
      {trend && (
        <div className="relative mt-3 flex items-center gap-1 text-xs">
          <span
            className={cn("font-semibold", trend.positive ? "text-success" : "text-destructive")}
          >
            {trend.positive ? "▲" : "▼"} {trend.value}
          </span>
          <span className="text-muted-foreground">vs last period</span>
        </div>
      )}
    </div>
  );
}
