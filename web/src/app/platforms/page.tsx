"use client";
import { AppShell } from "@/components/studio/app-shell";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { platformLabel } from "@/lib/format";
import { useApi } from "@/lib/use-api";

/** Silueta del formato a escala (alto fijo): se lee el aspecto de un vistazo. */
function Frame({ w, h }: { w: number; h: number }) {
  const H = 64;
  return (
    <span
      aria-hidden
      className="block rounded-sm border-2 border-text-muted"
      style={{ height: H, width: Math.max(16, Math.round((H * w) / h)) }}
    />
  );
}

export default function PlatformsPage() {
  const { data, error, loading, retry } = useApi(api.platforms, [], { key: "platforms", refetchOnFocus: false });

  return (
    <AppShell>
      <PageHeader
        eyebrow="Sistema"
        title="Plataformas"
        description="Especificaciones técnicas por red social: la fuente única que usan el render de masters y el QA (config/platforms.yaml). Por qué cada perfil, en docs/SOCIAL-DELIVERY.md."
      />
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar las plataformas" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="No hay plataformas configuradas." />
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((p) => (
            <li key={p.id}>
              <Card className="flex h-full items-center gap-4 p-4">
                <Frame w={p.resolution?.[0] ?? 9} h={p.resolution?.[1] ?? 16} />
                <div className="flex min-w-0 flex-col gap-2">
                  <div>
                    <h2 className="text-lead font-medium">{platformLabel(p.id)}</h2>
                    <p className="font-mono text-caption text-text-muted">{p.id}</p>
                  </div>
                  <dl className="grid grid-cols-3 gap-3">
                    <div>
                      <dt className="text-caption text-text-muted">Aspecto</dt>
                      <dd className="tabular-nums">{p.aspect}</dd>
                    </div>
                    <div>
                      <dt className="text-caption text-text-muted">Resolución</dt>
                      <dd className="tabular-nums">{p.resolution ? `${p.resolution[0]}×${p.resolution[1]}` : "—"}</dd>
                    </div>
                    <div>
                      <dt className="text-caption text-text-muted">Duración ideal</dt>
                      <dd className="tabular-nums">
                        {p.ideal_duration_s ? `${p.ideal_duration_s[0]}–${p.ideal_duration_s[1]} s` : "—"}
                      </dd>
                    </div>
                  </dl>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
