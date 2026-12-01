"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { ago, capabilityLabel, dateTime, execLabel, execTone, roleLabel } from "@/lib/format";
import type { JobRow } from "@/lib/types";
import { useApi } from "@/lib/use-api";

type Filter = "all" | "running" | "failed" | "done";
const POLL_MS = 10_000;

const MATCH: Record<Filter, (j: JobRow) => boolean> = {
  all: () => true,
  running: (j) => j.status === "RUNNING",
  failed: (j) => execTone(j.status) === "failed",
  done: (j) => j.status === "COMPLETED",
};

function duration(a: string | null, b: string | null): string {
  if (!a) return "—";
  const s = Math.round(((b ? new Date(b) : new Date()).getTime() - new Date(a).getTime()) / 1000);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${s % 60} s`;
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

export default function JobsPage() {
  const { data, error, loading, retry } = useApi(() => api.jobs(), [], { key: "jobs", pollMs: POLL_MS });
  const [filter, setFilter] = useState<Filter>("all");
  const [cap, setCap] = useState("any");
  const caps = useMemo(() => [...new Set((data ?? []).map((j) => j.capability).filter(Boolean))].sort(), [data]);
  const rows = (data ?? []).filter(MATCH[filter]).filter((j) => cap === "any" || j.capability === cap);
  const count = (f: Filter) => (data ?? []).filter(MATCH[f]).length;

  return (
    <AppShell>
      <PageHeader
        eyebrow="Sistema"
        title="Trabajos"
        description="Operaciones de producción como jobs durables: generación de imagen, vídeo y voz, previews y conformados de timeline, grafismo y renders de master."
      />
      {loading && !data ? (
        <LoadingState rows={6} />
      ) : error && !data ? (
        <ErrorState title="No se pudieron cargar los jobs" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="Todavía no se ha lanzado ningún job. Los lanzan los agentes (MCP capabilities) durante la producción." />
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <FilterTabs
              label="Estado del job"
              value={filter}
              onChange={setFilter}
              options={[
                { value: "all", label: "Todos", count: data.length },
                { value: "running", label: "En curso", count: count("running") },
                { value: "failed", label: "Fallidos", count: count("failed") },
                { value: "done", label: "Terminados", count: count("done") },
              ]}
            />
            {caps.length > 1 && (
              <FilterTabs
                label="Capacidad"
                value={cap}
                onChange={setCap}
                options={[{ value: "any", label: "Todas" }, ...caps.map((c) => ({ value: c, label: capabilityLabel(c) }))]}
              />
            )}
          </div>
          {error && (
            <ErrorState title="No se pudo actualizar" message={`Se muestran los últimos datos recibidos. ${error.message}`} onRetry={retry} />
          )}
          {rows.length === 0 ? (
            <EmptyState message="Ningún job coincide con el filtro." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Job</TableHead>
                  <TableHead>Estado</TableHead>
                  <TableHead>Proveedor</TableHead>
                  <TableHead>Pedido por</TableHead>
                  <TableHead>Campaña</TableHead>
                  <TableHead className="text-right">Duración</TableHead>
                  <TableHead>Inicio</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((j) => (
                  <TableRow key={j.job}>
                    <TableCell>
                      <Link href={`/jobs/${encodeURIComponent(j.job)}`} className="font-medium text-primary hover:underline">
                        {capabilityLabel(j.capability) || j.job}
                      </Link>
                      <p className="font-mono text-caption text-text-muted">{j.template || j.job}</p>
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={execTone(j.status)}>{execLabel(j.status)}</StatusBadge>
                    </TableCell>
                    <TableCell className="font-mono text-caption whitespace-nowrap">{j.provider || "por defecto"}</TableCell>
                    <TableCell>{j.requested_by ? roleLabel(j.requested_by) : "—"}</TableCell>
                    <TableCell>
                      {j.campaign_id ? (
                        <Link
                          href={`/campaigns/${encodeURIComponent(j.campaign_id)}`}
                          className="font-mono text-caption text-primary hover:underline"
                        >
                          {j.campaign_id}
                        </Link>
                      ) : (
                        <span className="text-text-muted">—</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right tabular-nums whitespace-nowrap">{duration(j.started_at, j.closed_at)}</TableCell>
                    <TableCell className="whitespace-nowrap text-text-muted" title={dateTime(j.started_at)}>
                      {ago(j.started_at)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </div>
      )}
    </AppShell>
  );
}
