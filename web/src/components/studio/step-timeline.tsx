import { cn } from "@/lib/utils";

export type StepState = "active" | "waiting" | "paused" | "failed" | "done" | "idle";

/**
 * Línea de tiempo de pasos (crear un vídeo, producirlo, analizar una referencia): los hechos, el actual y los que
 * faltan se distinguen por relleno y por texto para lectores de pantalla, nunca solo por color.
 * `state` dice cómo está el paso actual: trabajando (`active`, con el tally), esperando a una persona
 * (`waiting`), en pausa (sin animación), fallido o, con `done`, todos completos. `idle`: ninguno en curso (se ve solo
 * lo hecho). Con `compact` no se ven las etiquetas, pero el lector de pantalla las sigue leyendo.
 */
export function StepTimeline({
  steps,
  current,
  state = "active",
  compact,
  label,
  className,
}: {
  steps: readonly { label: string; hint?: string }[];
  current: number;
  state?: StepState;
  compact?: boolean;
  label: string;
  className?: string;
}) {
  const finished = state === "done";
  return (
    <ol aria-label={label} className={cn("flex w-full items-start gap-1", className)}>
      {steps.map((st, i) => {
        const s = finished || i < current ? "done" : i === current && state !== "idle" ? "current" : "todo";
        return (
          <li
            key={st.label}
            aria-current={s === "current" ? "step" : undefined}
            className="flex min-w-0 flex-1 flex-col gap-2"
            title={st.hint}
          >
            <span
              className={cn(
                "h-1 rounded-sm transition-colors",
                s === "done" && "bg-text-muted",
                s === "current" && state === "active" && "animate-pulse bg-primary",
                s === "current" && state === "waiting" && "bg-status-awaiting-fg",
                s === "current" && state === "paused" && "bg-text",
                s === "current" && state === "failed" && "bg-danger",
                s === "todo" && "bg-border",
              )}
            />
            {!compact && (
              <span className={cn("truncate text-caption", s === "current" ? "font-semibold text-text" : "text-text-muted")}>
                {st.label}
              </span>
            )}
            <span className="sr-only">
              {compact ? `${st.label}: ` : ": "}
              {s === "done"
                ? "hecho"
                : s === "current"
                  ? state === "waiting"
                    ? "te toca"
                    : state === "failed"
                      ? "falló"
                      : state === "paused"
                        ? "en pausa"
                        : "en curso"
                  : "pendiente"}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
