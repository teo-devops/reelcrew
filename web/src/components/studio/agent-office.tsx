"use client";
import { useEffect, useRef, useState } from "react";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { AGENT_STATE_LABEL, AGENT_STATE_TONE, roleLabel } from "@/lib/format";
import { createStudioOffice, type RolePositions, type StudioOffice } from "@/lib/office";
import type { AgentNow } from "@/lib/types";
import { cn } from "@/lib/utils";

export type OfficeRole = Partial<AgentNow> & { waitingHuman?: boolean };

/** Estado mostrado: un gate pendiente manda sobre lo que el agente estuviera haciendo. */
export function shownState(r: OfficeRole | undefined): string {
  if (r?.waitingHuman) return "waiting_human";
  return r?.state ?? "idle";
}

/**
 * La oficina: un personaje pixel-art por rol que trabaja, lee, espera a la GPU o levanta la mano cuando
 * tiene un gate pendiente (motor de pixel-agents, ver src/vendor/pixel-agents). Debajo, la misma
 * información en texto: es la vista accesible y la que queda si el canvas no carga.
 */
export function AgentOffice({
  roles,
  now,
  selected,
  onSelect,
}: {
  roles: string[];
  now: Record<string, OfficeRole>;
  selected: string | null;
  onSelect: (role: string) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const office = useRef<StudioOffice | null>(null);
  const [positions, setPositions] = useState<RolePositions>({});
  const [failure, setFailure] = useState<string>();
  const [ready, setReady] = useState(false);
  const key = roles.join(",");

  useEffect(() => {
    if (!canvas.current || !roles.length) return;
    let alive = true;
    let made: StudioOffice | null = null;
    setReady(false);
    setFailure(undefined);
    createStudioOffice(canvas.current, roles, (p) => alive && setPositions(p))
      .then((o) => {
        if (!alive) return o.stop();
        made = o;
        office.current = o;
        setReady(true);
      })
      .catch((e) => alive && setFailure(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
      made?.stop();
      office.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => {
    if (!ready || !office.current) return;
    for (const role of roles) {
      const r = now[role];
      office.current.setRole(role, r?.state ?? "idle", { tool: r?.tool, waitingHuman: r?.waitingHuman });
    }
  }, [now, ready, roles]);

  useEffect(() => {
    office.current?.select(selected);
  }, [selected, ready]);

  return (
    <div className="flex flex-col gap-4">
      {failure && <ErrorState title="No se pudo dibujar la oficina" message={`${failure}. Abajo tienes el estado de cada agente.`} />}
      {/* La parte visible de la oficina por defecto es ~5:3 (20×12 baldosas): así cabe a zoom 2 sin huecos */}
      <div className="relative aspect-[5/3] w-full overflow-hidden rounded-lg border border-border bg-surface-muted">
        {!ready && !failure && (
          <div className="absolute inset-4 flex flex-col gap-3">
            <p className="text-text-muted">Montando la oficina…</p>
            <LoadingState rows={1} />
          </div>
        )}
        <canvas
          ref={canvas}
          aria-hidden
          className="size-full cursor-pointer [image-rendering:pixelated]"
          onClick={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const role = office.current?.roleAt(e.clientX - rect.left, e.clientY - rect.top);
            if (role) onSelect(role);
          }}
        />
        {ready &&
          roles.map((role) => {
            const p = positions[role];
            const st = shownState(now[role]);
            // Solo se etiqueta a quien trabaja, espera o está elegido: los que pasean se amontonarían
            if (!p || (st === "idle" && selected !== role)) return null;
            return (
              <button
                key={role}
                type="button"
                tabIndex={-1}
                onClick={() => onSelect(role)}
                className={cn(
                  "absolute -translate-x-1/2 -translate-y-full cursor-pointer rounded-sm border px-1 text-caption whitespace-nowrap",
                  selected === role ? "border-primary bg-surface text-text" : "border-border bg-surface text-text-muted",
                  st === "error" && "border-danger text-danger",
                )}
                // Posición del personaje en el canvas: dato del motor, no un valor de diseño
                style={{ left: p.x, top: p.y }}
              >
                {roleLabel(role)}
              </button>
            );
          })}
      </div>
      <ul aria-label="Qué hace cada agente" className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {roles.map((role) => {
          const st = shownState(now[role]);
          return (
            <li key={role}>
              <button
                type="button"
                aria-pressed={selected === role}
                onClick={() => onSelect(role)}
                className={cn(
                  "flex w-full cursor-pointer items-center justify-between gap-2 rounded-md border px-3 py-2 text-left transition-colors",
                  selected === role ? "border-primary bg-surface" : "border-border bg-surface hover:bg-surface-muted",
                )}
              >
                <span className="flex min-w-0 flex-col">
                  <span className="font-medium">{roleLabel(role)}</span>
                  {now[role]?.task_id && (
                    <span className="truncate font-mono text-caption text-text-muted">{now[role]?.task_id}</span>
                  )}
                </span>
                <StatusBadge status={AGENT_STATE_TONE[st] ?? "pending"}>{AGENT_STATE_LABEL[st] ?? st}</StatusBadge>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
