"use client";
import { cn } from "@/lib/utils";

/** Filtro de una sola opción (segmentado). Cada opción dice si está activa con aria-pressed. */
export function FilterTabs<T extends string>({
  label,
  value,
  onChange,
  options,
  className,
}: {
  label: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; count?: number }[];
  className?: string;
}) {
  return (
    <div role="group" aria-label={label} className={cn("inline-flex flex-wrap gap-1 rounded-md border border-border bg-surface p-1", className)}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(o.value)}
            className={cn(
              "inline-flex h-7 cursor-pointer items-center justify-center gap-2 rounded-sm px-3 text-caption font-medium transition-colors",
              on ? "bg-surface-muted text-text" : "text-text-muted hover:text-text",
            )}
          >
            {o.label}
            {o.count !== undefined && <span className="tabular-nums text-text-muted">{o.count}</span>}
          </button>
        );
      })}
    </div>
  );
}
