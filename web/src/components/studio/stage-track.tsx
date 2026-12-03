import { CREATIVE_STEPS, creativeStep, stageLabel } from "@/lib/format";
import { StatusBadge } from "./status-badge";
import { StepTimeline } from "./step-timeline";

/**
 * Los pasos de un vídeo (Preparar → Plan creativo → Producción → Revisión final → Listo) a partir de la etapa de
 * su campaña. `waiting`: hay una revisión pendiente de una persona (el paso actual se marca «te toca»).
 */
export function StageTrack({
  stage,
  waiting,
  paused,
  compact,
  className,
}: {
  stage: string | null;
  waiting?: boolean;
  /** Pausada por una persona: el paso actual se ve, sin animación de «trabajando». */
  paused?: boolean;
  compact?: boolean;
  className?: string;
}) {
  const at = creativeStep(stage);
  const finished = stage === "done" || stage === "completed";
  // Detenida, cancelada o rechazada: no se sabe en qué paso iba; se dice con palabras en vez de pintar pasos vacíos
  if (at < 0 && !finished && stage)
    return (
      <div className={className}>
        <StatusBadge status={stage === "rejected" ? "rejected" : "failed"}>{stageLabel(stage)}</StatusBadge>
      </div>
    );
  return (
    <StepTimeline
      steps={CREATIVE_STEPS}
      current={at}
      state={finished ? "done" : waiting ? "waiting" : paused ? "paused" : at < 0 ? "idle" : "active"}
      compact={compact}
      label={`Etapa: ${stageLabel(stage)}`}
      className={className}
    />
  );
}
