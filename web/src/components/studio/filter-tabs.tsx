"use client";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Filtro de una sola opción (segmentado). Cada opción dice si está activa con aria-pressed.
 * Con `iconOnly`, cada opción enseña su `icon` y su texto queda para lectores de pantalla (y como `title`).
 */
export function FilterTabs<T extends string>({
  label,
  value,
  onChange,
  options,
  className,
  iconOnly,
  large,
}: {
  label: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; count?: number; icon?: LucideIcon }[];
  className?: string;
  iconOnly?: boolean;
  /** Botones de 40 px (áreas táctiles). */
  large?: boolean;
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
            title={iconOnly ? o.label : undefined}
            className={cn(
              "inline-flex cursor-pointer items-center justify-center gap-2 rounded-sm text-caption font-medium transition-colors",
              large ? "h-10" : "h-7",
              iconOnly ? (large ? "w-11" : "w-8") : "px-3",
              on ? "bg-surface-muted text-text" : "text-text-muted hover:text-text",
            )}
          >
            {o.icon && <o.icon className="size-4 shrink-0" aria-hidden />}
            {iconOnly ? <span className="sr-only">{o.label}</span> : o.label}
            {o.count !== undefined && <span className="tabular-nums text-text-muted">{o.count}</span>}
          </button>
        );
      })}
    </div>
  );
}
