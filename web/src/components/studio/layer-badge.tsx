import { LAYER_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";

const TONE = {
  bronze: "bg-layer-bronze-bg text-layer-bronze-fg",
  silver: "bg-layer-silver-bg text-layer-silver-fg",
  gold: "bg-layer-gold-bg text-layer-gold-fg",
} as const;

/** Capa del lago (bronze/silver/gold): color del theme y siempre su nombre. */
export function LayerBadge({ layer, className }: { layer: keyof typeof TONE; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-sm px-2 text-caption font-medium whitespace-nowrap",
        TONE[layer] ?? TONE.silver,
        className,
      )}
    >
      {LAYER_LABEL[layer] ?? layer}
    </span>
  );
}

/** Etiqueta neutra (skill, MCP, cola, parámetro…). */
export function Tag({ children, mono, className }: { children: React.ReactNode; mono?: boolean; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-sm border border-border bg-surface-muted px-2 text-caption text-text-muted whitespace-nowrap",
        mono && "font-mono",
        className,
      )}
    >
      {children}
    </span>
  );
}
