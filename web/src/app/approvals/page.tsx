"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { GateList } from "@/components/studio/gate-list";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { api } from "@/lib/api";
import { GATE_KIND_LABEL } from "@/lib/format";
import type { GateKind, InboxGate } from "@/lib/types";
import { useApi } from "@/lib/use-api";

type View = "pending" | "all";
type Kind = "any" | GateKind;
const POLL_MS = 15_000;

export default function ApprovalsPage() {
  const [view, setView] = useState<View>("pending");
  const [kind, setKind] = useState<Kind>("any");
  const { data, error, loading, retry } = useApi(() => api.inbox(view), [view], {
    key: `inbox:${view}`,
    pollMs: POLL_MS,
  });

  const rows = useMemo(() => (data ?? []).filter((g) => kind === "any" || g.kind === kind), [data, kind]);
  // Agrupado por campaña: se revisa campaña a campaña
  const groups = useMemo(() => {
    const m = new Map<string, InboxGate[]>();
    for (const g of rows) m.set(g.campaign_id, [...(m.get(g.campaign_id) ?? []), g]);
    return [...m.entries()];
  }, [rows]);
  const count = (k: Kind) => (data ?? []).filter((g) => k === "any" || g.kind === k).length;

  return (
    <AppShell>
      <PageHeader
        eyebrow="Estudio"
        title="Por revisar"
        description="Donde el estudio espera tu visto bueno: el plan creativo, las piezas que piden revisión y la versión final de cada vídeo."
      />
      <div className="flex flex-wrap items-center gap-3">
        <FilterTabs
          label="Estado de las revisiones"
          value={view}
          onChange={setView}
          options={[
            { value: "pending", label: "Pendientes" },
            { value: "all", label: "Todos" },
          ]}
        />
        <FilterTabs
          label="Tipo de revisión"
          value={kind}
          onChange={setKind}
          options={[
            { value: "any", label: "Todos los tipos", count: count("any") },
            ...(Object.keys(GATE_KIND_LABEL) as GateKind[]).map((k) => ({
              value: k,
              label: GATE_KIND_LABEL[k],
              count: count(k),
            })),
          ]}
        />
      </div>

      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error && !data ? (
        <ErrorState title="No se pudieron cargar las aprobaciones" message={error.message} onRetry={retry} />
      ) : groups.length === 0 ? (
        <EmptyState message={view === "pending" ? "Nada pendiente de revisar ahora mismo." : "No hay revisiones en los vídeos en marcha."} />
      ) : (
        groups.map(([cid, gs]) => (
          <Section
            key={cid}
            id={`cmp-${cid}`}
            title={gs[0].campaign_title || cid}
            action={
              <Link href={`/campaigns/${encodeURIComponent(cid)}`} className="text-primary hover:underline">
                Ver campaña
              </Link>
            }
          >
            <GateList gates={gs} showStatus={view === "all"} />
          </Section>
        ))
      )}
      {error && data && (
        <ErrorState title="No se pudo actualizar" message={`Se muestran los últimos datos recibidos. ${error.message}`} onRetry={retry} />
      )}
    </AppShell>
  );
}
