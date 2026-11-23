"use client";
import Link from "next/link";
import { AppShell } from "@/components/studio/app-shell";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { dateTime, stageLabel, usd } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export default function CampaignsPage() {
  const { data, error, loading, retry } = useApi(api.campaigns);

  return (
    <AppShell>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-title font-medium">Campañas</h1>
        <Button asChild>
          <Link href="/campaigns/new">Nueva campaña</Link>
        </Button>
      </div>

      {loading && !data ? (
        <LoadingState rows={5} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar las campañas" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="Aún no hay campañas">
          <Button asChild variant="secondary">
            <Link href="/campaigns/new">Nueva campaña</Link>
          </Button>
        </EmptyState>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Título</TableHead>
              <TableHead className="text-right">Vídeos</TableHead>
              <TableHead>Etapa</TableHead>
              <TableHead className="text-right">Gates pendientes</TableHead>
              <TableHead className="text-right">Coste (USD)</TableHead>
              <TableHead>Creada</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.map((c) => (
              <TableRow key={c.campaign_id}>
                <TableCell>
                  <Link
                    href={`/campaigns/${encodeURIComponent(c.campaign_id)}`}
                    className="font-medium text-primary hover:underline"
                  >
                    {c.title}
                  </Link>
                </TableCell>
                <TableCell className="text-right tabular-nums">{c.videos}</TableCell>
                <TableCell>{stageLabel(c.stage)}</TableCell>
                <TableCell className="text-right">
                  {c.pending_gates > 0 ? (
                    <StatusBadge status="awaiting_approval" className="tabular-nums">
                      {c.pending_gates}
                    </StatusBadge>
                  ) : (
                    <span className="tabular-nums text-text-muted">0</span>
                  )}
                </TableCell>
                <TableCell className="text-right tabular-nums">{usd(c.cost_usd)}</TableCell>
                <TableCell className="text-text-muted">{dateTime(c.created_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </AppShell>
  );
}
