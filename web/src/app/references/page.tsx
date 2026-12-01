"use client";
import Link from "next/link";
import { useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { ReferenceCard } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { BenchmarkDialog, CompareDialog } from "./compare-dialog";
import { NewReferenceDialog } from "./new-reference-dialog";
import { ReferenceBadge } from "./reference-badge";

type View = "active" | "archived";
const POLL_MS = 10_000;

function RefCard({ r }: { r: ReferenceCard }) {
  return (
    <Card className="flex h-full flex-col gap-3 p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-1">
          <h2 className="text-lead font-medium">
            <Link href={`/references/${encodeURIComponent(r.ref_id)}`} className="hover:underline">
              {r.name}
            </Link>
          </h2>
          <p className="truncate font-mono text-caption text-text-muted">{r.ref_id}</p>
        </div>
        <ReferenceBadge card={r} />
      </div>
      {(r.summary || r.note) && <p className="text-caption text-text-muted">{r.summary || r.note}</p>}
      {r.measured && (
        <dl className="grid grid-cols-2 gap-3">
          <div>
            <dt className="text-caption text-text-muted">Corta cada</dt>
            <dd className="tabular-nums">{r.asl_s == null ? "—" : `${Number(r.asl_s.toFixed(1))} s`}</dd>
          </div>
          <div>
            <dt className="text-caption text-text-muted">Habla</dt>
            <dd className="tabular-nums">{r.wpm == null ? "—" : `${Math.round(r.wpm)} palabras/min`}</dd>
          </div>
        </dl>
      )}
      {r.palette.length > 0 && (
        // Las muestras son el dato (colores medidos del vídeo), no estilo de la web
        <div className="flex h-10 overflow-hidden rounded-md border border-border" aria-hidden>
          {r.palette.map((c) => (
            <span key={c} className="flex-1" style={{ background: c }} title={c} />
          ))}
        </div>
      )}
    </Card>
  );
}

export default function ReferencesPage() {
  const [view, setView] = useState<View>("active");
  // Sin refetchOnFocus: false (a diferencia de Voces): al volver a la pestaña se ven los análisis que han acabado
  // Mientras alguna se analiza, la lista se refresca sola (como la ficha)
  const [polling, setPolling] = useState(false);
  const active = useApi(
    async () => {
      const r = await api.references();
      setPolling(r.some((x) => x.stage === "measuring" || x.stage === "reading"));
      return r;
    },
    [],
    { key: "references", pollMs: polling ? POLL_MS : undefined },
  );
  const archived = useApi(() => api.references(true), [], { key: "references:archived" });
  const { data, error, loading, retry } = view === "active" ? active : archived;
  const saved = useApi(api.benchmarks, [], { key: "references:benchmarks" });
  const names = Object.fromEntries([...(active.data ?? []), ...(archived.data ?? [])].map((r) => [r.ref_id, r.name]));

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Referencias"
        description="Sube un vídeo cuyo estilo te guste: la plataforma mide cómo está montado (ritmo, subtítulos, zooms, color, música) y describe su línea gráfica. Luego lo eliges como estilo de una campaña o comparas varios."
        actions={
          <>
            <CompareDialog refs={active.data ?? []} onSaved={saved.retry} />
            <NewReferenceDialog />
          </>
        }
      />
      <FilterTabs
        label="Qué referencias ver"
        value={view}
        onChange={setView}
        options={[
          { value: "active", label: "Activas", count: active.data?.length },
          { value: "archived", label: "Archivadas", count: archived.data?.length },
        ]}
      />
      {loading && !data ? (
        <LoadingState rows={3} />
      ) : error ? (
        <ErrorState title="No se pudieron leer las referencias" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState
          message={
            view === "archived"
              ? "No hay referencias archivadas."
              : "No hay referencias. Usa «Nueva referencia» con un vídeo cuyo estilo quieras estudiar."
          }
        />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((r) => (
            <li key={r.ref_id}>
              <RefCard r={r} />
            </li>
          ))}
        </ul>
      )}
      {(saved.loading || saved.error || (saved.data?.length ?? 0) > 0) && (
        <Section id="benchmarks" title="Comparaciones guardadas" description="Qué comparten y qué distingue a cada grupo de referencias.">
          {saved.loading && !saved.data ? (
            <LoadingState rows={1} />
          ) : saved.error ? (
            <ErrorState title="No se pudieron leer las comparaciones" message={saved.error.message} onRetry={saved.retry} />
          ) : (
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {saved.data!.map((b) => (
                <li key={b.path}>
                  <Card className="flex h-full flex-col gap-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-lead font-medium">{b.title}</h3>
                      <BenchmarkDialog b={b} names={names} />
                    </div>
                    <p className="text-caption text-text-muted">{b.references.map((r) => names[r] ?? r).join(" · ")}</p>
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}
    </AppShell>
  );
}
