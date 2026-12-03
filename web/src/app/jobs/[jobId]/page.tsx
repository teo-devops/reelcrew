"use client";
import Link from "next/link";
import { use } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { MediaPreview } from "@/components/studio/media-preview";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Card } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";
import { capabilityLabel, execLabel, execTone } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const POLL_MS = 5_000;

export default function JobPage({ params }: { params: Promise<{ jobId: string }> }) {
  const { jobId } = use(params);
  const { data, error, loading, retry } = useApi(() => api.job(jobId), [jobId], {
    key: `job:${jobId}`,
    pollMs: POLL_MS,
  });
  const res = data?.result;

  return (
    <AppShell>
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/jobs" className="hover:text-text">
          Trabajos
        </Link>{" "}
        / <span className="font-mono">{jobId}</span>
      </nav>
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error && !data ? (
        error instanceof ApiError && error.status === 404 ? (
          <ErrorState title="Job no encontrado" message={`No existe ningún job con id ${jobId}.`} />
        ) : (
          <ErrorState title="No se pudo cargar el job" message={error.message} onRetry={retry} />
        )
      ) : data ? (
        <>
          <PageHeader
            title={res ? capabilityLabel(res.capability) : jobId}
            description={res ? `Proveedor ${res.provider}` : (data.hint ?? undefined)}
            actions={<StatusBadge status={execTone(data.status)}>{execLabel(data.status)}</StatusBadge>}
          />
          {data.error && <ErrorState title="El job falló" message={data.error} />}
          {res && (
            <>
              <Section id="outputs" title="Salidas" description="Ficheros que dejó el job en el lago.">
                {res.outputs.length === 0 ? (
                  <EmptyState message="El job no dejó ficheros." />
                ) : (
                  <ul className="flex flex-col gap-4">
                    {res.outputs.map((o) => (
                      <li key={o.path}>
                        <Card className="p-4">
                          <MediaPreview asset={o} showLayer />
                        </Card>
                      </li>
                    ))}
                  </ul>
                )}
              </Section>
              {Object.keys(res.detail).length > 0 && (
                <Section id="detail" title="Detalle" description="Ruta elegida, desborde y datos técnicos del adaptador.">
                  <Card className="p-4">
                    <dl className="grid gap-3 md:grid-cols-2">
                      {Object.entries(res.detail).map(([k, v]) => (
                        <div key={k} className="min-w-0">
                          <dt className="text-caption text-text-muted">{k}</dt>
                          <dd className="font-mono text-caption break-all">
                            {typeof v === "string" || typeof v === "number" ? String(v) : JSON.stringify(v)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </Card>
                </Section>
              )}
            </>
          )}
        </>
      ) : null}
    </AppShell>
  );
}
