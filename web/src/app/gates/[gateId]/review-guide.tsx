"use client";
import { ArrowDown } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/field";
import type { GateKind } from "@/lib/types";

/** Qué se decide en cada revisión, en una frase (va bajo el título). */
export const GATE_PURPOSE: Record<GateKind, string> = {
  "creative-plan": "El estudio propone cómo será el vídeo. Si lo apruebas, empieza a producirlo.",
  task: "Una pieza del vídeo que pide tu visto bueno antes de seguir.",
  "final-review": "El vídeo terminado. Si lo apruebas, se prepara la descarga para cada red.",
  "task-failed": "Una tarea no salió tras sus reintentos: decides cómo seguir.",
  budget: "Este vídeo ha gastado su parte del presupuesto: decides si sigue.",
  "resolve-session": "Puedes terminar color y mezcla tú en Resolve, o seguir sin hacerlo.",
};

/** Qué mirar en cada revisión: una lista corta y concreta, sin jerga. */
const WHAT_TO_CHECK: Record<GateKind, string[]> = {
  "creative-plan": [
    "¿La idea y el mensaje son lo que quieres contar?",
    "¿El gancho de los 3 primeros segundos haría que alguien se quede?",
    "¿Cada red lleva lo que pediste (subtítulos, voz, grafismo)?",
    "Si algo no encaja, pide cambios con una nota concreta: el estudio rehace el plan.",
  ],
  task: [
    "¿Se lee el texto? ¿Algo importante cae donde lo tapa la interfaz de la red?",
    "Comprueba lo que debe cumplir (abajo).",
    "Si pides cambios, di qué y dónde (el segundo del vídeo).",
  ],
  "final-review": [
    "Reprodúcelo entero y con sonido, como lo vería alguien en la red.",
    "¿Subtítulos y rótulos se leen, no tapan caras y quedan fuera de lo que tapa la interfaz de la red?",
    "¿El inicio engancha y el final tiene la llamada a la acción?",
    "Si pides cambios, di qué y dónde (el segundo del vídeo).",
  ],
  "task-failed": [
    "Lee por qué falló.",
    "Reintentar si fue algo pasajero; saltar si no es imprescindible; parar si el vídeo no puede seguir así.",
  ],
  budget: ["Ampliar deja que termine con un poco más de presupuesto; parar lo deja como está."],
  "resolve-session": [
    "Abre la sesión en la estación con Resolve con el comando de abajo.",
    "Cuando termines, «Renderizar desde Resolve»; si no vas a hacerlo, «Seguir sin Resolve».",
  ],
};

/** La guía de la revisión, con el mismo aspecto que `Guide` (la del asistente): una ayuda, no una sección más. */
export function WhatToCheck({ kind, hasCriteria }: { kind: GateKind; hasCriteria: boolean }) {
  const items = WHAT_TO_CHECK[kind].filter((x) => hasCriteria || !x.startsWith("Comprueba lo que debe cumplir"));
  return (
    <aside aria-label="Qué mirar" className="flex flex-col gap-1 border-l-2 border-primary pl-4">
      <p className="text-caption font-semibold uppercase tracking-wide text-text-muted">Qué mirar</p>
      <ul className="flex list-disc flex-col gap-1 pl-5">
        {items.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
    </aside>
  );
}

/** Lo que debe cumplir, como lista para ir marcando mientras se revisa (solo ayuda: no se guarda ni se envía). */
export function Criteria({ items }: { items: string[] }) {
  const [done, setDone] = useState<Set<number>>(new Set());
  if (!items.length) return null;
  return (
    <section aria-labelledby="criteria-title" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="criteria-title" className="text-section font-medium">
          Lo que debe cumplir
        </h2>
        <p className="text-caption text-text-muted">
          Márcalo mientras lo revisas: es solo una ayuda, no se guarda ({done.size} de {items.length}).
        </p>
      </div>
      <ul className="flex flex-col gap-2">
        {items.map((a, i) => (
          <li key={i} className="flex items-start gap-3">
            <Checkbox
              id={`criterio-${i}`}
              checked={done.has(i)}
              onCheckedChange={(on) =>
                setDone((s) => {
                  const n = new Set(s);
                  if (on === true) n.add(i);
                  else n.delete(i);
                  return n;
                })
              }
            />
            <Label htmlFor={`criterio-${i}`} className="cursor-pointer font-normal">
              {a}
            </Label>
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * Barra fija abajo «Ir a decidir» mientras la decisión no se ve: revisar puede ser largo (vídeo, criterios,
 * historial) y la decisión no debe perderse al final de la página.
 */
export function DecideBar({ target }: { target: string }) {
  const [hidden, setHidden] = useState(true);
  useEffect(() => {
    const el = document.getElementById(target);
    if (!el || typeof IntersectionObserver === "undefined") return;
    // La primera llamada del observador llega enseguida con la visibilidad real: sin parpadeo inicial
    const io = new IntersectionObserver(([e]) => setHidden(e.isIntersecting), { rootMargin: "0px 0px -20% 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [target]);
  if (hidden) return null;
  return (
    <div className="sticky bottom-4 z-10 flex justify-end">
      <Button asChild>
        <a href={`#${target}`}>
          Ir a decidir
          <ArrowDown aria-hidden className="size-4" />
        </a>
      </Button>
    </div>
  );
}
