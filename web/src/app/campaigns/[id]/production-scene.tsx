"use client";
import { NextStep } from "@/components/studio/guide";
import { Slate } from "@/components/studio/slate";
import { StageTrack } from "@/components/studio/stage-track";
import { StatusBadge } from "@/components/studio/status-badge";
import { CREATIVE_STEPS, creativeStep, GATE_KIND_LABEL, roleLabel } from "@/lib/format";
import type { AssetRef, Gate, MockupSpec, StatusView } from "@/lib/types";

/** Lo que el estudio está haciendo ahora, en palabras: las tareas en curso (quién y para qué) o, si no hay, el paso. */
export function nowDoing(children: StatusView[], stage: string | null): string[] {
  const running = children.flatMap((c) =>
    (c.graph?.tasks ?? []).filter((t) => c.tasks[t.id] === "running").map((t) => `${roleLabel(t.role)}: ${t.objective}`),
  );
  if (running.length) return running.slice(0, 3);
  const step = CREATIVE_STEPS[creativeStep(stage)];
  return step ? [step.hint] : [];
}

/**
 * La escena de un vídeo en producción: el lienzo (el master cuando ya está aprobado; si no, el formato de la red
 * con la luz de «trabajando»), los pasos y qué toca ahora: revisar algo, esperar o descargar.
 */
export function ProductionScene({
  stage,
  running,
  paused,
  cancelled,
  pending,
  pendingContext,
  loadingGates,
  master,
  spec,
  doing,
}: {
  stage: string | null;
  running: boolean;
  paused: boolean;
  /** Cancelada por una persona: no se sigue (no es una pausa). */
  cancelled?: boolean;
  pending: Gate[];
  /** Dónde está la primera revisión pendiente (vídeo y entregable), en palabras. */
  pendingContext?: string;
  /** Las revisiones aún no han llegado: no se dice «Ahora mismo» ni «Listo» antes de saber si te toca. */
  loadingGates?: boolean;
  master?: AssetRef | null;
  spec?: MockupSpec;
  doing: string[];
}) {
  const done = stage === "done" || stage === "completed";
  const first = pending[0];
  return (
    <section
      aria-labelledby="escena-title"
      className="grid gap-6 rounded-lg border border-border bg-surface p-4 md:grid-cols-[minmax(0,12rem)_minmax(0,1fr)] md:p-6"
    >
      {/* En móvil, primero cómo va (lo que se viene a mirar) y después un lienzo pequeño */}
      <div className="order-2 mx-auto w-40 md:order-1 md:w-full">
        {master?.url ? (
          // El vídeo terminado, con controles: es lo que se publica
          <video
            src={master.url}
            controls
            playsInline
            preload="metadata"
            aria-label="Vídeo terminado"
            className="aspect-[9/16] w-full rounded-lg border border-border bg-media object-contain"
          />
        ) : (
          <Slate
            live={running && !paused && !cancelled && !pending.length}
            spec={spec}
            label={done ? "Vídeo terminado" : "Lienzo del vídeo en producción"}
          />
        )}
      </div>
      <div className="order-1 flex min-w-0 flex-col gap-6 md:order-2">
        <div className="flex flex-col gap-3">
          <h2 id="escena-title" className="text-section font-medium">
            Cómo va
          </h2>
          {cancelled ? (
            <div>
              <StatusBadge status="rejected">Cancelada</StatusBadge>
            </div>
          ) : (
            <StageTrack stage={stage} waiting={pending.length > 0} paused={paused} />
          )}
        </div>
        {cancelled ? (
          <NextStep tone="info" title="Cancelada">
            Este vídeo no se sigue produciendo. Lo ya hecho se conserva; para rehacerlo, crea un vídeo nuevo.
          </NextStep>
        ) : first ? (
          <NextStep
            title={
              pending.length > 1
                ? `Te tocan ${pending.length} revisiones`
                : first.kind === "task-failed"
                  ? "Algo falló: decide cómo seguir"
                  : first.kind === "budget"
                    ? "Se acabó el presupuesto: decide si sigue"
                    : `Te toca: ${first.kind === "task" ? first.title : GATE_KIND_LABEL[first.kind].toLowerCase()}`
            }
            href={first.review_in === "kitsu" && first.kitsu_url ? undefined : `/gates/${encodeURIComponent(first.id)}`}
            action="Revisar ahora"
          >
            {pendingContext && <span className="block text-caption text-text-muted">{pendingContext}</span>}
            El estudio está esperando tu visto bueno para seguir.
            {first.review_in === "kitsu" && " Esta revisión se hace en Kitsu (enlace abajo)."}
          </NextStep>
        ) : loadingGates ? null : done ? (
          <NextStep tone="info" title="Listo para publicar" href="#resultado" action="Ver y descargar">
            Cada red tiene su versión, con las instrucciones para subirla.
          </NextStep>
        ) : paused ? (
          <NextStep tone="info" title="En pausa">
            Nadie trabaja en este vídeo hasta que lo reanudes.
          </NextStep>
        ) : running ? (
          <NextStep tone="info" title="Ahora mismo">
            <ul className="flex list-disc flex-col gap-1 pl-5">
              {doing.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
          </NextStep>
        ) : null}
      </div>
    </section>
  );
}
