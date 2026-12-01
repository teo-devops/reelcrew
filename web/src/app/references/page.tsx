"use client";
import Link from "next/link";
import { AppShell } from "@/components/studio/app-shell";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { CompareDialog } from "./compare-dialog";
import { NewReferenceDialog } from "./new-reference-dialog";

const num = (v: number | null, unit: string) => (v == null ? "—" : `${Number(v.toFixed(1))} ${unit}`);

export default function ReferencesPage() {
  // Sin refetchOnFocus: false (a diferencia de Voces): al volver a la pestaña se ven los análisis que han acabado
  const { data, error, loading, retry } = useApi(api.references, [], { key: "references" });

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Referencias"
        description="Vídeos cuyo estilo quieres estudiar o replicar. Cada uno se mide (ritmo, subtítulos, rótulos, zooms, transiciones, color, audio) y se lee su línea gráfica; luego puedes elegirlo como estilo de una campaña o comparar varios."
        actions={
          <>
            <CompareDialog refs={data ?? []} />
            <NewReferenceDialog />
          </>
        }
      />
      {loading && !data ? (
        <LoadingState rows={3} />
      ) : error ? (
        <ErrorState title="No se pudieron leer las referencias" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="No hay referencias. Usa «Nueva referencia» con un vídeo cuyo estilo quieras estudiar." />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((r) => (
            <li key={r.ref_id}>
              <Card className="flex h-full flex-col gap-3 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 flex-col gap-1">
                    <h2 className="text-lead font-medium">
                      <Link href={`/references/${encodeURIComponent(r.ref_id)}`} className="hover:underline">
                        {r.ref_id}
                      </Link>
                    </h2>
                    <p className="truncate font-mono text-caption text-text-muted">{r.video.split("/").pop()}</p>
                  </div>
                  {r.analyzed ? (
                    <StatusBadge status="done">Analizada</StatusBadge>
                  ) : (
                    <StatusBadge status="pending">Sin analizar</StatusBadge>
                  )}
                </div>
                {r.summary && <p className="text-caption text-text-muted">{r.summary}</p>}
                {r.analyzed && (
                  <dl className="grid grid-cols-2 gap-3">
                    <div>
                      <dt className="text-caption text-text-muted">Plano medio</dt>
                      <dd className="tabular-nums">{num(r.asl_s, "s")}</dd>
                    </div>
                    <div>
                      <dt className="text-caption text-text-muted">Palabras por minuto</dt>
                      <dd className="tabular-nums">{r.wpm == null ? "—" : Math.round(r.wpm)}</dd>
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
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
