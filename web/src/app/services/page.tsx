"use client";
import { AppShell } from "@/components/studio/app-shell";
import { LayerBadge } from "@/components/studio/layer-badge";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { HealthCheck, HealthStatus, ServiceInfo, TaskStatus } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const POLL_MS = 30_000;

// Mismos tonos y textos que Sistema → Salud
const TONE: Record<HealthStatus, TaskStatus> = { ok: "done", warn: "awaiting_approval", fail: "failed", skip: "pending" };
const LABEL: Record<HealthStatus, string> = { ok: "Bien", warn: "Aviso", fail: "Fallo", skip: "Sin comprobar" };
const SEVERITY: Record<HealthStatus, number> = { fail: 3, warn: 2, skip: 1, ok: 0 };

/** Estado de un servicio = el peor de sus comprobaciones en /ops/health; null si no tiene o no se sabe. */
function serviceStatus(s: ServiceInfo, checks: HealthCheck[] | undefined): { status: HealthStatus; hint: string } | null {
  const mine = (checks ?? []).filter((c) => s.checks.includes(c.id));
  if (!mine.length) return null;
  const worst = mine.reduce((a, b) => (SEVERITY[b.status] > SEVERITY[a.status] ? b : a));
  return { status: worst.status, hint: worst.status === "ok" ? "" : worst.hint || worst.summary };
}

function OutLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="w-fit text-primary hover:underline">
      {children}
      <span className="sr-only"> (se abre en otra pestaña)</span>
    </a>
  );
}

export default function ServicesPage() {
  const { data, error, loading, retry } = useApi(api.services, [], { key: "services", refetchOnFocus: false });
  // Misma clave que Salud: comparten la última medida
  const health = useApi(api.health, [], { key: "ops:health", pollMs: POLL_MS });

  return (
    <AppShell>
      <PageHeader
        eyebrow="Sistema"
        title="Servicios"
        description="Las piezas de la plataforma: qué hace cada una, dónde abrirla y si funciona ahora mismo. Debajo, dónde se guarda el material."
      />
      {loading && !data ? (
        <LoadingState rows={6} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar los servicios" message={error.message} onRetry={retry} />
      ) : !data?.services.length ? (
        <EmptyState message="No hay servicios que mostrar." />
      ) : (
        <>
          {health.error && !health.data && (
            <ErrorState
              title="No se pudo obtener el diagnóstico"
              message={`Los servicios se muestran sin estado. ${health.error.message}`}
              onRetry={health.retry}
            />
          )}
          <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {data.services.map((s) => {
              const st = serviceStatus(s, health.data?.checks);
              return (
                <li key={s.id}>
                  <Card className="flex h-full flex-col gap-2 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <h2 className="text-lead font-medium">{s.name}</h2>
                      {st && <StatusBadge status={TONE[st.status]}>{LABEL[st.status]}</StatusBadge>}
                    </div>
                    <p className="text-text-muted">{s.purpose}</p>
                    {st?.hint && <p className="text-caption text-text-muted">{st.hint}</p>}
                    <div className="mt-auto flex flex-col gap-1 pt-2">
                      {s.url ? (
                        <OutLink href={s.url}>Abrir {s.name}</OutLink>
                      ) : s.enabled === false ? (
                        <p className="text-caption text-text-muted">No está activado en esta instalación.</p>
                      ) : null}
                      {(s.endpoint || s.url) && (
                        <p className="font-mono text-caption text-text-muted break-all">{s.endpoint || s.url}</p>
                      )}
                    </div>
                  </Card>
                </li>
              );
            })}
          </ul>

          <Section
            id="material"
            title="Dónde está el material"
            description={
              <>
                Todo vive en el repositorio <span className="font-mono">{data.storage.repo}</span> de lakeFS, que guarda
                los ficheros en el bucket <span className="font-mono">{data.storage.bucket}</span>. Cada campaña trabaja
                en su rama <span className="font-mono">{data.storage.campaign_branch}</span>.
              </>
            }
            action={<OutLink href={data.storage.lakefs_url}>Abrir el repositorio en lakeFS</OutLink>}
          >
            <Card className="flex flex-col gap-2 p-4">
              <div className="flex flex-wrap items-center gap-2">
                {data.storage.persistent ? (
                  <StatusBadge status="done">Persistente</StatusBadge>
                ) : (
                  <StatusBadge status="awaiting_approval">Sin persistencia</StatusBadge>
                )}
                <span className="text-text-muted">
                  {data.storage.persistent
                    ? "El material sobrevive a reiniciar o borrar los pods."
                    : "Si se borran los pods del almacenamiento, el material se pierde."}
                </span>
              </div>
              {data.storage.data_dir && (
                <p className="text-caption text-text-muted">
                  En disco: <span className="font-mono break-all">{data.storage.data_dir}</span>
                </p>
              )}
            </Card>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Capa</TableHead>
                  <TableHead>Qué hay</TableHead>
                  <TableHead>Rama</TableHead>
                  <TableHead>Ruta</TableHead>
                  <TableHead>
                    <span className="sr-only">Enlace</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.storage.layers.map((l) => (
                  <TableRow key={l.layer}>
                    <TableCell>
                      <LayerBadge layer={l.layer} />
                    </TableCell>
                    <TableCell>{l.what}</TableCell>
                    <TableCell className="font-mono text-caption whitespace-nowrap text-text-muted">{l.branch}</TableCell>
                    <TableCell className="font-mono text-caption break-all">{l.pattern}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      <OutLink href={l.url}>Ver en lakeFS</OutLink>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        </>
      )}
    </AppShell>
  );
}
