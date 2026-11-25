"use client";
import Link from "next/link";
import { AppShell } from "@/components/studio/app-shell";
import { GateList } from "@/components/studio/gate-list";
import { PageHeader, Section } from "@/components/studio/page-header";
import { StageTrack } from "@/components/studio/stage-track";
import { Stat, StatRow } from "@/components/studio/stat";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { ago, capabilityLabel, execLabel, execTone, stageLabel, usd } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const POLL_MS = 15_000;
const SHOW = 5;

export default function OverviewPage() {
  const campaigns = useApi(api.campaigns, [], { key: "campaigns", pollMs: POLL_MS });
  const inbox = useApi(() => api.inbox(), [], { key: "inbox:pending", pollMs: POLL_MS });
  const jobs = useApi(() => api.jobs(), [], { key: "jobs", pollMs: POLL_MS });

  const running = (campaigns.data ?? []).filter((c) => c.temporal_status === "RUNNING");
  const runningJobs = (jobs.data ?? []).filter((j) => j.status === "RUNNING");
  const spend = running.reduce((a, c) => a + (c.cost_usd ?? 0), 0);
  const dash = (ready: boolean, v: React.ReactNode) => (ready ? v : "—");

  return (
    <AppShell>
      <PageHeader
        title="Resumen"
        description="Lo que espera tu decisión, lo que está en producción y lo que se está generando ahora."
        actions={
          <Button asChild>
            <Link href="/campaigns/new">Nueva campaña</Link>
          </Button>
        }
      />

      <StatRow>
        <Stat
          label="Pendiente de ti"
          value={dash(!!inbox.data, inbox.data?.length)}
          note="aprobaciones abiertas"
          href="/approvals"
          tone={inbox.data?.length ? "attention" : "default"}
        />
        <Stat
          label="En producción"
          value={dash(!!campaigns.data, running.length)}
          note={`de ${campaigns.data?.length ?? "—"} campañas recientes`}
          href="/campaigns"
        />
        <Stat
          label="Jobs en curso"
          value={dash(!!jobs.data, runningJobs.length)}
          note="generación, previews y renders"
          href="/jobs"
        />
        <Stat label="Coste en marcha" value={dash(!!campaigns.data, usd(spend))} note="campañas en producción" />
      </StatRow>

      <Section
        id="inbox"
        title="Pendiente de ti"
        action={
          (inbox.data?.length ?? 0) > SHOW && (
            <Link href="/approvals" className="text-primary hover:underline">
              Ver las {inbox.data!.length}
            </Link>
          )
        }
      >
        {inbox.loading && !inbox.data ? (
          <LoadingState rows={2} />
        ) : inbox.error && !inbox.data ? (
          <ErrorState title="No se pudieron cargar las aprobaciones" message={inbox.error.message} onRetry={inbox.retry} />
        ) : !inbox.data?.length ? (
          <EmptyState message="Nada pendiente de aprobar ahora mismo." />
        ) : (
          <GateList gates={inbox.data.slice(0, SHOW)} />
        )}
      </Section>

      <div className="grid gap-8 xl:grid-cols-2">
        <Section
          id="running"
          title="En producción"
          action={
            <Link href="/campaigns" className="text-primary hover:underline">
              Todas las campañas
            </Link>
          }
        >
          {campaigns.loading && !campaigns.data ? (
            <LoadingState rows={3} />
          ) : campaigns.error && !campaigns.data ? (
            <ErrorState title="No se pudieron cargar las campañas" message={campaigns.error.message} onRetry={campaigns.retry} />
          ) : running.length === 0 ? (
            <EmptyState message="Ninguna campaña en marcha. Si es tu primera vez, «Empezar» te guía paso a paso.">
              <Button asChild variant="secondary">
                <Link href="/start">Empezar</Link>
              </Button>
            </EmptyState>
          ) : (
            <ul className="flex flex-col gap-3">
              {running.slice(0, SHOW).map((c) => (
                <li key={c.campaign_id}>
                  <Card className="flex flex-col gap-3 p-4">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <Link
                        href={`/campaigns/${encodeURIComponent(c.campaign_id)}`}
                        className="font-medium text-primary hover:underline"
                      >
                        {c.title}
                      </Link>
                      <span className="text-caption text-text-muted">
                        {stageLabel(c.stage)} · {c.videos} {c.videos === 1 ? "vídeo" : "vídeos"} · {usd(c.cost_usd)}
                      </span>
                    </div>
                    <StageTrack stage={c.stage} compact />
                    {c.pending_gates > 0 && (
                      <div>
                        <StatusBadge status="awaiting_approval">
                          {c.pending_gates} {c.pending_gates === 1 ? "aprobación" : "aprobaciones"} pendiente
                          {c.pending_gates === 1 ? "" : "s"}
                        </StatusBadge>
                      </div>
                    )}
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section
          id="jobs"
          title="Jobs recientes"
          action={
            <Link href="/jobs" className="text-primary hover:underline">
              Todos los jobs
            </Link>
          }
        >
          {jobs.loading && !jobs.data ? (
            <LoadingState rows={3} />
          ) : jobs.error && !jobs.data ? (
            <ErrorState title="No se pudieron cargar los jobs" message={jobs.error.message} onRetry={jobs.retry} />
          ) : !jobs.data?.length ? (
            <EmptyState message="Todavía no se ha lanzado ningún job." />
          ) : (
            <ul className="flex flex-col divide-y divide-border rounded-lg border border-border bg-surface">
              {jobs.data.slice(0, SHOW).map((j) => (
                <li key={j.job} className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div className="flex min-w-0 flex-col gap-1">
                    <Link href={`/jobs/${encodeURIComponent(j.job)}`} className="font-medium text-primary hover:underline">
                      {capabilityLabel(j.capability)}
                      {j.template && <span className="font-normal text-text-muted"> · {j.template}</span>}
                    </Link>
                    <span className="text-caption text-text-muted">
                      {[j.provider, j.requested_by, ago(j.started_at)].filter(Boolean).join(" · ")}
                    </span>
                  </div>
                  <StatusBadge status={execTone(j.status)}>{execLabel(j.status)}</StatusBadge>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </AppShell>
  );
}
