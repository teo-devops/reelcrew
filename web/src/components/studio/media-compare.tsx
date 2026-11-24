"use client";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { CompareToggle, LookCompareProvider, useLookCompare } from "@/vendor/openreel/compare-context";

export interface CompareItem {
  id: string;
  /** Título de la columna (p. ej. "t03 · seed 42"). */
  title: ReactNode;
  /** El medio y lo que se quiera debajo (medidas, valoración). */
  body: ReactNode;
}

function Grid({ items, columns }: { items: CompareItem[]; columns: 2 | 3 | 4 }) {
  const { compare } = useLookCompare();
  const shown = compare ? items.slice(0, 2) : items;
  return (
    <ul
      className={cn(
        "grid gap-4",
        compare ? "md:grid-cols-2" : { 2: "md:grid-cols-2", 3: "md:grid-cols-2 xl:grid-cols-3", 4: "md:grid-cols-2 xl:grid-cols-4" }[columns],
      )}
    >
      {shown.map((it, i) => (
        <li key={it.id} className="flex flex-col gap-3 rounded-lg border border-border bg-surface p-4">
          <div className="flex items-center gap-2">
            {compare && <span className="font-mono text-caption font-medium text-primary">{i === 0 ? "A" : "B"}</span>}
            <h3 className="text-body font-medium">{it.title}</h3>
          </div>
          {it.body}
        </li>
      ))}
    </ul>
  );
}

/**
 * Rejilla de variantes (takes de voz, runs del Playground). El interruptor A/B deja solo las dos primeras
 * lado a lado: el orden lo decide quien llama (p. ej. las marcadas para comparar primero).
 */
export function MediaCompare({
  items,
  columns = 3,
  toolbar,
}: {
  items: CompareItem[];
  columns?: 2 | 3 | 4;
  toolbar?: ReactNode;
}) {
  return (
    <LookCompareProvider>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">{toolbar}</div>
          {items.length >= 2 && <CompareToggle testId="media-compare-toggle" />}
        </div>
        <Grid items={items} columns={columns} />
      </div>
    </LookCompareProvider>
  );
}
