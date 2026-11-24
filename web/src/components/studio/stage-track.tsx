import { CAMPAIGN_STAGES, stageLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Riel de etapas de una campaña: de la rama de lakeFS a gold. Las etapas hechas, la actual y las que
 * faltan se distinguen por relleno y texto (la actual va marcada con aria-current), nunca solo por color.
 */
export function StageTrack({ stage, compact, className }: { stage: string | null; compact?: boolean; className?: string }) {
  const s = stage?.startsWith("qa") ? "producing" : stage === "rejected" || stage === "failed" ? null : stage;
  const finished = stage === "done" || stage === "completed";
  const at = s ? CAMPAIGN_STAGES.indexOf(s as (typeof CAMPAIGN_STAGES)[number]) : -1;
  const broken = stage === "rejected" || stage === "failed";
  return (
    <ol
      aria-label={`Etapa: ${stageLabel(stage)}`}
      className={cn("flex w-full items-center gap-1", className)}
    >
      {CAMPAIGN_STAGES.map((st, i) => {
        const state = finished || i < at ? "done" : i === at ? "current" : "todo";
        return (
          <li
            key={st}
            aria-current={state === "current" ? "step" : undefined}
            className="flex min-w-0 flex-1 flex-col gap-1"
            title={stageLabel(st)}
          >
            <span
              className={cn(
                "h-1 rounded-sm",
                state === "done" && "bg-primary",
                state === "current" && (broken ? "bg-danger" : "bg-status-awaiting-fg"),
                state === "todo" && "bg-border",
              )}
            />
            {!compact && (
              <span
                className={cn(
                  "truncate text-caption",
                  state === "current" ? "font-medium text-text" : "text-text-muted",
                )}
              >
                {stageLabel(st)}
              </span>
            )}
            <span className="sr-only">{state === "done" ? "hecha" : state === "current" ? "en curso" : "pendiente"}</span>
          </li>
        );
      })}
    </ol>
  );
}
