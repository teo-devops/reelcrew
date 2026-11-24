import Link from "next/link";
import { Button } from "@/components/ui/button";
import { GATE_KIND_LABEL, GATE_STATUS_LABEL, GATE_TONE, revisionLabel, roleLabel } from "@/lib/format";
import type { InboxGate } from "@/lib/types";
import { StatusBadge } from "./status-badge";

/**
 * Lista de gates de varias campañas (bandeja y resumen): qué es, de qué campaña, quién lo pide y dónde
 * se revisa. Los de Kitsu abren Kitsu; los de la web, la página del gate.
 */
export function GateList({ gates, showStatus }: { gates: InboxGate[]; showStatus?: boolean }) {
  return (
    <ul className="flex flex-col divide-y divide-border rounded-lg border border-border bg-surface">
      {gates.map((g) => {
        const title = g.kind === "task" ? g.title : GATE_KIND_LABEL[g.kind];
        const where = [
          g.campaign_title,
          g.role && roleLabel(g.role),
          revisionLabel(g.id),
          g.review_in === "kitsu" ? "se revisa en Kitsu" : "se revisa aquí",
        ].filter(Boolean);
        return (
          <li key={g.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
            <div className="flex min-w-0 flex-col gap-1">
              <span className="flex flex-wrap items-center gap-2 font-medium">
                {title}
                {showStatus && (
                  <StatusBadge status={GATE_TONE[g.status] ?? "pending"}>
                    {GATE_STATUS_LABEL[g.status] ?? g.status}
                    {g.decided_by ? ` · ${g.decided_by}` : ""}
                  </StatusBadge>
                )}
              </span>
              <span className="text-caption text-text-muted">{where.join(" · ")}</span>
            </div>
            {g.status !== "pending" ? (
              <Button asChild variant="ghost" size="sm">
                <Link href={`/gates/${encodeURIComponent(g.id)}`}>Ver</Link>
              </Button>
            ) : g.review_in === "kitsu" && g.kitsu_url ? (
              <Button asChild variant="secondary" size="sm">
                <a href={g.kitsu_url} target="_blank" rel="noreferrer">
                  Revisar en Kitsu<span className="sr-only"> (se abre en otra pestaña)</span>
                </a>
              </Button>
            ) : (
              <Button asChild size="sm">
                <Link href={`/gates/${encodeURIComponent(g.id)}`}>Revisar</Link>
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
