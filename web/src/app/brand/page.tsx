"use client";
import { Plus } from "lucide-react";
import Link from "next/link";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { ImportDialog } from "./import-dialog";

const SOURCE_LABEL: Record<string, string> = {
  seed: "Semilla (config/brand)",
  manual: "Creado aquí",
  dtcg: "Importado de tokens",
  url: "Importado de URL",
  figma: "Importado de Figma",
};

export default function BrandPage() {
  const { data, error, loading, retry } = useApi(api.brandKits, [], { key: "brand-kits", refetchOnFocus: false });

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Marca"
        description="Brand kits versionados: colores por rol, tipografías, logos, movimiento, voz y estilo de generación. Cada campaña fija la versión que usa; publicar un cambio no altera lo ya renderizado."
        actions={
          <>
            <ImportDialog />
            <Button asChild>
              <Link href="/brand/new">
                <Plus className="size-4" aria-hidden />
                Nuevo kit
              </Link>
            </Button>
          </>
        }
      />
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar los brand kits" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="No hay brand kits. Crea uno o impórtalo de unos tokens, una web o Figma." />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((kit) => (
            <li key={kit.id}>
              <Card className="flex h-full flex-col gap-4 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 flex-col gap-1">
                    <h2 className="text-lead font-medium">
                      <Link href={`/brand/${encodeURIComponent(kit.id)}`} className="hover:underline">
                        {kit.name}
                      </Link>
                    </h2>
                    <p className="font-mono text-caption text-text-muted">
                      {kit.id} · {kit.version ? `v${kit.version}` : "sin publicar"}
                    </p>
                  </div>
                  <Tag>{SOURCE_LABEL[kit.source.type] ?? kit.source.type}</Tag>
                </div>
                {/* Las muestras son el dato (colores del kit), no estilo de la web */}
                <div className="flex h-10 overflow-hidden rounded-md border border-border" aria-hidden>
                  {Object.entries(kit.colors)
                    .slice(0, 10)
                    .map(([role, hex]) => (
                      <span key={role} className="flex-1" style={{ background: hex }} title={`${role} ${hex}`} />
                    ))}
                </div>
                <dl className="grid grid-cols-2 gap-3">
                  <div>
                    <dt className="text-caption text-text-muted">Titulares</dt>
                    <dd className="truncate">{kit.fonts.display}</dd>
                  </div>
                  <div>
                    <dt className="text-caption text-text-muted">Texto</dt>
                    <dd className="truncate">{kit.fonts.body}</dd>
                  </div>
                  <div>
                    <dt className="text-caption text-text-muted">Versiones</dt>
                    <dd className="tabular-nums">{kit.versions.length || "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-caption text-text-muted">Logos</dt>
                    <dd className="tabular-nums">{kit.logos || "—"}</dd>
                  </div>
                </dl>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
