"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { PageHeader } from "@/components/studio/page-header";
import { AppShell, CREATE_HREF } from "@/components/studio/app-shell";
import { StageTrack } from "@/components/studio/stage-track";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { dateTime, stageLabel, usd } from "@/lib/format";
import type { CampaignRow } from "@/lib/types";
import { useApi } from "@/lib/use-api";

type Filter = "active" | "attention" | "closed" | "all";
const POLL_MS = 15_000;

const MATCH: Record<Filter, (c: CampaignRow) => boolean> = {
  active: (c) => c.temporal_status === "RUNNING",
  attention: (c) => c.pending_gates > 0,
  closed: (c) => c.temporal_status !== "RUNNING",
  all: () => true,
};

export default function CampaignsPage() {
  const { data, error, loading, retry } = useApi(api.campaigns, [], { key: "campaigns", pollMs: POLL_MS });
  const [filter, setFilter] = useState<Filter>("active");
  const [q, setQ] = useState("");

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data ?? [])
      .filter(MATCH[filter])
      .filter((c) => !needle || c.title.toLowerCase().includes(needle) || c.campaign_id.includes(needle));
  }, [data, filter, q]);

  const count = (f: Filter) => (data ?? []).filter(MATCH[f]).length;

  return (
    <AppShell>
      <PageHeader
        eyebrow="Estudio"
        title="Mis vídeos"
        description="Todo lo que el estudio está produciendo o ya ha terminado. Una campaña puede llevar varios vídeos."
        actions={
          <Button asChild>
            <Link href={CREATE_HREF}>Crear vídeo</Link>
          </Button>
        }
      />

      {loading && !data ? (
        <LoadingState rows={5} />
      ) : error && !data ? (
        <ErrorState title="No se pudieron cargar tus vídeos" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="Aún no has creado ningún vídeo.">
          <Button asChild variant="secondary">
            <Link href={CREATE_HREF}>Crear vídeo</Link>
          </Button>
        </EmptyState>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <FilterTabs
              label="Filtrar campañas"
              value={filter}
              onChange={setFilter}
              options={[
                { value: "active", label: "En marcha", count: count("active") },
                { value: "attention", label: "Esperan revisión", count: count("attention") },
                { value: "closed", label: "Cerradas", count: count("closed") },
                { value: "all", label: "Todas", count: data.length },
              ]}
            />
            <Input
              type="search"
              aria-label="Buscar campaña por título o id"
              placeholder="Buscar campaña…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="w-64 max-w-full"
            />
          </div>
          {error && (
            <ErrorState
              title="No se pudo actualizar la lista"
              message={`Se muestran los últimos datos recibidos. ${error.message}`}
              onRetry={retry}
            />
          )}
          {rows.length === 0 ? (
            <EmptyState message="Ninguna campaña coincide con el filtro." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Título</TableHead>
                  <TableHead className="w-64">Etapa</TableHead>
                  <TableHead className="text-right">Vídeos</TableHead>
                  <TableHead className="text-right">Por revisar</TableHead>
                  <TableHead className="text-right">Coste (USD)</TableHead>
                  <TableHead>Creada</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((c) => (
                  <TableRow key={c.campaign_id}>
                    <TableCell>
                      <Link
                        href={`/campaigns/${encodeURIComponent(c.campaign_id)}`}
                        className="font-medium text-primary hover:underline"
                      >
                        {c.title}
                      </Link>
                      <p className="font-mono text-caption text-text-muted">{c.campaign_id}</p>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-col gap-1">
                        <span>{stageLabel(c.stage)}</span>
                        <StageTrack stage={c.stage} waiting={c.pending_gates > 0} compact />
                      </div>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{c.videos}</TableCell>
                    <TableCell className="text-right">
                      {c.pending_gates > 0 ? (
                        <StatusBadge status="awaiting_approval" className="tabular-nums">
                          {c.pending_gates}
                        </StatusBadge>
                      ) : (
                        <span className="tabular-nums text-text-muted">0</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right tabular-nums whitespace-nowrap">{usd(c.cost_usd)}</TableCell>
                    <TableCell className="whitespace-nowrap text-text-muted">{dateTime(c.created_at)}</TableCell>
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
