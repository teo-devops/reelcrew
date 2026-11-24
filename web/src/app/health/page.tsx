"use client";
import { useMemo, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader, Section } from "@/components/studio/page-header";
import { Stat, StatRow } from "@/components/studio/stat";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { ago, dateTime } from "@/lib/format";
import type { HealthCheck, HealthStatus, TaskStatus } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const POLL_MS = 30_000;

const TONE: Record<HealthStatus, TaskStatus> = { ok: "done", warn: "awaiting_approval", fail: "failed", skip: "pending" };
const LABEL: Record<HealthStatus, string> = { ok: "Bien", warn: "Aviso", fail: "Fallo", skip: "Sin comprobar" };
const SEVERITY: Record<HealthStatus, number> = { fail: 2, warn: 1, ok: 0, skip: 0 };

const AREA_LABEL: Record<string, string> = {
  config: "Configuración",
  llm: "Modelo de lenguaje",
  temporal: "Orquestación (Temporal)",
  storage: "Almacenamiento (lakeFS + S3)",
  database: "Base de datos",
  observability: "Trazas",
  workers: "Workers por cola",
  providers: "Proveedores por capacidad",
};
/** Orden de lectura = orden de diagnóstico: cada área tapa a las siguientes. */
const AREA_ORDER = ["config", "temporal", "database", "storage", "workers", "providers", "llm", "observability"];

type Filter = "problems" | "all";

function CheckRow({ c }: { c: HealthCheck }) {
  const people = Array.isArray(c.detail.needed_by) ? (c.detail.needed_by as string[]) : [];
  return (
    <li className="flex flex-col gap-2 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">{c.summary}</span>
        <StatusBadge status={TONE[c.status]}>{LABEL[c.status]}</StatusBadge>
      </div>
      {c.hint && c.status !== "ok" && <p className="text-text-muted">{c.hint}</p>}
      {people.length > 0 && (
        <ul className="flex flex-wrap gap-1" aria-label="Quién usa esta cola">
          {people.map((p) => (
            <li key={p}>
              <Tag>{p}</Tag>
            </li>
          ))}
        </ul>
      )}
      <details>
        <summary className="cursor-pointer text-caption text-text-muted">
          Detalle medido · <span className="font-mono">{c.id}</span>
        </summary>
        <pre className="mt-2 overflow-x-auto rounded-md bg-surface-muted p-3 font-mono text-caption">
          {JSON.stringify(c.detail, null, 2)}
        </pre>
      </details>
    </li>
  );
}

export default function HealthPage() {
  const { data, error, loading, retry } = useApi(api.health, [], { key: "ops:health", pollMs: POLL_MS });
  const [filter, setFilter] = useState<Filter>("problems");

  const groups = useMemo(() => {
    const shown = (data?.checks ?? []).filter((c) => filter === "all" || c.status === "warn" || c.status === "fail");
    const by = new Map<string, HealthCheck[]>();
    for (const c of shown) by.set(c.area, [...(by.get(c.area) ?? []), c]);
    // Lo que bloquea primero: áreas con fallos, luego con avisos; dentro, el orden de diagnóstico.
    // Y dentro de cada área, los fallos antes que los avisos.
    const worst = (cs: HealthCheck[]) => Math.max(...cs.map((c) => SEVERITY[c.status]));
    for (const cs of by.values()) cs.sort((a, b) => SEVERITY[b.status] - SEVERITY[a.status]);
    return [...by.entries()].sort(
      ([a, ca], [b, cb]) => worst(cb) - worst(ca) || AREA_ORDER.indexOf(a) - AREA_ORDER.indexOf(b),
    );
  }, [data, filter]);

  return (
    <AppShell>
      <PageHeader
        eyebrow="Sistema"
        title="Salud"
        description={
          <>
            Diagnóstico de esta instalación: dependencias, colas con worker, proveedores y configuración. Es lo mismo
            que ven <code className="font-mono">studio-doctor</code> y la IA a través del MCP{" "}
            <code className="font-mono">studio-ops</code>.
          </>
        }
        actions={
          <Button variant="secondary" onClick={() => void retry()} disabled={loading}>
            {loading ? "Comprobando…" : "Comprobar ahora"}
          </Button>
        }
      />
      {loading && !data ? (
        <LoadingState rows={6} />
      ) : error && !data ? (
        <ErrorState title="No se pudo obtener el diagnóstico" message={error.message} onRetry={retry} />
      ) : data ? (
        <>
          <StatRow>
            <Stat
              label="Estado"
              value={LABEL[data.status]}
              note={<span title={dateTime(data.at)}>comprobado {ago(data.at)}</span>}
              tone={data.status === "ok" ? "default" : "attention"}
            />
            <Stat label="Fallos" value={data.counts.fail} note="bloquean la producción" />
            <Stat label="Avisos" value={data.counts.warn} note="funciona, con limitaciones" />
            <Stat label="Bien" value={data.counts.ok} note={`${data.duration_ms} ms en comprobarlo todo`} />
          </StatRow>
          {error && (
            <ErrorState title="No se pudo actualizar" message={`Se muestra el último diagnóstico. ${error.message}`} onRetry={retry} />
          )}
          <FilterTabs
            label="Qué comprobaciones mostrar"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "problems", label: "Avisos y fallos", count: data.counts.warn + data.counts.fail },
              { value: "all", label: "Todas", count: data.checks.length },
            ]}
          />
          {groups.length === 0 ? (
            <EmptyState message="Todo en orden: ninguna comprobación con avisos ni fallos." />
          ) : (
            groups.map(([area, checks]) => (
              <Section key={area} id={`area-${area}`} title={AREA_LABEL[area] ?? area}>
                <ul className="flex flex-col divide-y divide-border rounded-lg border border-border bg-surface">
                  {checks.map((c) => (
                    <CheckRow key={c.id} c={c} />
                  ))}
                </ul>
              </Section>
            ))
          )}
        </>
      ) : null}
    </AppShell>
  );
}
