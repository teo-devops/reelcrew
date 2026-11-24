"use client";
import { EventType } from "@ag-ui/core";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { AgentNow, CampaignStatus } from "@/lib/types";
import { StatusBadge } from "./status-badge";

type Meta = { role?: string; task_id?: string; deliverable_id?: string; video_id?: string; run_id?: string; campaign_id?: string };
type WireEvent = {
  type: string;
  metadata?: Meta;
  runId?: string;
  toolCallId?: string;
  toolCallName?: string;
  delta?: string;
  /** Texto del resultado de una herramienta, u objeto en ACTIVITY_SNAPSHOT. */
  content?: string | object;
  message?: string;
  snapshot?: unknown;
  name?: string;
  value?: unknown;
  subagentRunId?: string;
  activityType?: string;
};
type Item = { kind: "text" | "tool" | "result"; text: string; error?: boolean };
export type Run = {
  id: string;
  role: string;
  task: string;
  campaign: string;
  state: "running" | "done" | "failed";
  items: Item[];
  at: number;
};
type ActivityContent = AgentNow & { ts?: number };

const MAX_RUNS = 12;
const MAX_ITEMS = 6;

/** JSON Patch de primer nivel (lo que emite la API: add/replace/remove sobre claves del estado). */
function applyDelta<T extends object>(base: T, ops: { op: string; path: string; value?: unknown }[]): T {
  const next: Record<string, unknown> = { ...(base as Record<string, unknown>) };
  for (const o of ops) {
    const key = o.path.slice(1).replace(/~1/g, "/").replace(/~0/g, "~");
    if (o.op === "remove") delete next[key];
    else next[key] = o.value;
  }
  return next as T;
}

/**
 * Actividad en vivo de los agentes (eventos AG-UI por SSE desde la API): ejecuciones por rol (subagentes),
 * qué hace cada rol ahora (ACTIVITY_SNAPSHOT) y el estado de la campaña (snapshot + deltas). Al reconectar,
 * el navegador manda Last-Event-ID y la API repite lo que no se vio.
 */
export function useAgentRuns(
  url: string,
  {
    onSnapshot,
    onActivity,
    maxRuns = MAX_RUNS,
  }: { onSnapshot?: (s: CampaignStatus) => void; onActivity?: (a: ActivityContent) => void; maxRuns?: number } = {},
) {
  const [runs, setRuns] = useState<Record<string, Run>>({});
  const [connected, setConnected] = useState<boolean | null>(null);
  const snap = useRef(onSnapshot);
  const act = useRef(onActivity);
  snap.current = onSnapshot;
  act.current = onActivity;

  useEffect(() => {
    let state: CampaignStatus | null = null;
    setRuns({});
    const es = new EventSource(url);
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false); // EventSource reintenta solo (con Last-Event-ID)
    es.onmessage = (m) => {
      let ev: WireEvent;
      try {
        ev = JSON.parse(m.data);
      } catch {
        return;
      }
      if (ev.type === EventType.STATE_SNAPSHOT) {
        state = ev.snapshot as CampaignStatus;
        snap.current?.(state);
        return;
      }
      if (ev.type === EventType.STATE_DELTA) {
        if (state) {
          state = applyDelta(state, (ev.delta ?? []) as { op: string; path: string; value?: unknown }[]);
          snap.current?.(state);
        }
        return;
      }
      if (ev.type === EventType.ACTIVITY_SNAPSHOT) {
        if (ev.activityType === "studio.agent") act.current?.(ev.content as unknown as ActivityContent);
        return;
      }
      const meta = ev.metadata ?? {};
      const id = meta.run_id || ev.subagentRunId || ev.runId;
      if (!id) return;
      setRuns((prev) => {
        const run: Run = prev[id] ?? {
          id,
          role: meta.role ?? ev.name ?? "",
          task: meta.task_id ?? "",
          campaign: meta.campaign_id ?? "",
          state: "running",
          items: [],
          at: Date.now(),
        };
        const push = (it: Item) => ({ ...run, items: [...run.items, it].slice(-MAX_ITEMS), at: Date.now() });
        let next: Run = run;
        switch (ev.type) {
          case EventType.SUBAGENT_STARTED:
          case EventType.RUN_STARTED:
            next = { ...run, state: "running" };
            break;
          case EventType.TEXT_MESSAGE_CHUNK:
            next = push({ kind: "text", text: ev.delta ?? "" });
            break;
          case EventType.TOOL_CALL_START:
            next = push({ kind: "tool", text: ev.toolCallName ?? "herramienta" });
            break;
          case EventType.TOOL_CALL_RESULT:
            next = (meta as Meta & { is_error?: boolean }).is_error
              ? push({ kind: "result", text: typeof ev.content === "string" ? ev.content : "", error: true })
              : run;
            break;
          case EventType.SUBAGENT_FINISHED:
          case EventType.RUN_FINISHED:
            next = { ...run, state: "done", at: Date.now() };
            break;
          case EventType.SUBAGENT_ERROR:
          case EventType.RUN_ERROR:
            next = { ...push({ kind: "result", text: ev.message ?? "", error: true }), state: "failed" };
            break;
          default:
            return prev;
        }
        const all = { ...prev, [id]: next };
        const keep = Object.values(all)
          .sort((a, b) => b.at - a.at)
          .slice(0, maxRuns);
        return Object.fromEntries(keep.map((r) => [r.id, r]));
      });
    };
    return () => es.close();
  }, [url, maxRuns]);

  const list = Object.values(runs).sort(
    (a, b) => Number(b.state === "running") - Number(a.state === "running") || b.at - a.at,
  );
  return { runs: list, connected };
}

/** Lista de ejecuciones con sus últimos pasos (texto, herramientas, errores). */
export function RunLog({
  runs,
  empty = "Ningún agente trabajando ahora",
  showRole = true,
  emptyWhen = "idle",
}: {
  runs: Run[];
  empty?: string;
  showRole?: boolean;
  /** idle: el aviso sale si nadie está en curso (actividad de una campaña); none: solo si no hay ejecuciones. */
  emptyWhen?: "idle" | "none";
}) {
  const isEmpty = emptyWhen === "none" ? !runs.length : !runs.some((r) => r.state === "running");
  return (
    <div aria-live="polite" className="flex flex-col gap-3">
      {isEmpty && <p className="text-text-muted">{empty}</p>}
      {runs.map((r) => (
        <article key={r.id} className="flex flex-col gap-2 border-t border-border pt-3 first:border-0 first:pt-0">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-body font-medium">
              {showRole ? r.role || "agente" : r.campaign || "Ejecución"}
              {r.task && <span className="font-mono text-caption text-text-muted"> · {r.task}</span>}
            </h3>
            <StatusBadge status={r.state === "running" ? "running" : r.state === "done" ? "done" : "failed"} />
          </div>
          {r.items.length > 0 && (
            <ul className="flex flex-col gap-1 text-caption">
              {r.items.map((it, i) => (
                <li
                  key={i}
                  className={
                    it.kind === "tool" ? "font-mono text-text-muted" : it.error ? "text-danger" : "text-text line-clamp-3"
                  }
                >
                  {it.kind === "tool" ? `→ ${it.text}` : it.text}
                </li>
              ))}
            </ul>
          )}
        </article>
      ))}
    </div>
  );
}

/** Actividad en vivo de los agentes de una campaña; entrega los estados a la página para refrescarla. */
export function AgentActivity({
  campaignId,
  onSnapshot,
}: {
  campaignId: string;
  onSnapshot?: (s: CampaignStatus) => void;
}) {
  const { runs, connected } = useAgentRuns(api.activityUrl(campaignId), { onSnapshot });
  return (
    <section aria-labelledby="activity-title" className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 id="activity-title" className="text-section font-medium">
          Actividad de los agentes
        </h2>
        {connected === false && <span className="text-caption text-text-muted">Reconectando…</span>}
      </div>
      <RunLog runs={runs} />
    </section>
  );
}
