"use client";
import { EventType } from "@ag-ui/core";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { CampaignStatus } from "@/lib/types";
import { StatusBadge } from "./status-badge";

type Meta = { role?: string; task_id?: string; deliverable_id?: string; video_id?: string; run_id?: string };
type WireEvent = {
  type: string;
  metadata?: Meta;
  runId?: string;
  toolCallId?: string;
  toolCallName?: string;
  delta?: string;
  content?: string;
  message?: string;
  snapshot?: unknown;
  name?: string;
  value?: unknown;
};
type Item = { kind: "text" | "tool" | "result"; text: string; error?: boolean };
type Run = { id: string; role: string; task: string; state: "running" | "done" | "failed"; items: Item[]; at: number };

const MAX_RUNS = 12;
const MAX_ITEMS = 6;

/**
 * Actividad en vivo de los agentes de una campaña (eventos AG-UI por SSE desde la API).
 * También entrega los snapshots de estado a la página para que se refresque sin recargar.
 */
export function AgentActivity({
  campaignId,
  onSnapshot,
}: {
  campaignId: string;
  onSnapshot?: (s: CampaignStatus) => void;
}) {
  const [runs, setRuns] = useState<Record<string, Run>>({});
  const [connected, setConnected] = useState<boolean | null>(null);
  const snap = useRef(onSnapshot);
  snap.current = onSnapshot;

  useEffect(() => {
    const es = new EventSource(api.activityUrl(campaignId));
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false); // EventSource reintenta solo
    es.onmessage = (m) => {
      let ev: WireEvent;
      try {
        ev = JSON.parse(m.data);
      } catch {
        return;
      }
      if (ev.type === EventType.STATE_SNAPSHOT) {
        snap.current?.(ev.snapshot as CampaignStatus);
        return;
      }
      const meta = ev.metadata ?? {};
      const id = meta.run_id || ev.runId;
      if (!id) return;
      setRuns((prev) => {
        const run: Run = prev[id] ?? {
          id,
          role: meta.role ?? "",
          task: meta.task_id ?? "",
          state: "running",
          items: [],
          at: Date.now(),
        };
        const push = (it: Item) => ({ ...run, items: [...run.items, it].slice(-MAX_ITEMS), at: Date.now() });
        let next: Run = run;
        switch (ev.type) {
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
              ? push({ kind: "result", text: ev.content ?? "", error: true })
              : run;
            break;
          case EventType.RUN_FINISHED:
            next = { ...run, state: "done", at: Date.now() };
            break;
          case EventType.RUN_ERROR:
            next = { ...push({ kind: "result", text: ev.message ?? "", error: true }), state: "failed" };
            break;
          default:
            return prev;
        }
        const all = { ...prev, [id]: next };
        const keep = Object.values(all)
          .sort((a, b) => b.at - a.at)
          .slice(0, MAX_RUNS);
        return Object.fromEntries(keep.map((r) => [r.id, r]));
      });
    };
    return () => es.close();
  }, [campaignId]);

  const list = Object.values(runs).sort(
    (a, b) => Number(b.state === "running") - Number(a.state === "running") || b.at - a.at,
  );

  return (
    <section aria-labelledby="activity-title" className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 id="activity-title" className="text-section font-medium">
          Actividad de los agentes
        </h2>
        {connected === false && <span className="text-caption text-text-muted">Reconectando…</span>}
      </div>
      <div aria-live="polite" className="flex flex-col gap-3">
        {!list.some((r) => r.state === "running") && <p className="text-text-muted">Ningún agente trabajando ahora</p>}
        {list.map((r) => (
            <article key={r.id} className="flex flex-col gap-2 border-t border-border pt-3 first:border-0 first:pt-0">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-body font-medium">
                  {r.role || "agente"}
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
                        it.kind === "tool"
                          ? "font-mono text-text-muted"
                          : it.error
                            ? "text-danger"
                            : "text-text line-clamp-3"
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
    </section>
  );
}
