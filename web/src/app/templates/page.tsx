"use client";
import { useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";

type Tab = "generation" | "overlay";
const FAMILY_LABEL: Record<string, string> = { image: "Imagen", video: "Vídeo", voice: "Voz" };
const ENGINE_LABEL: Record<string, string> = { reelkit: "reelkit", hyperframes: "HyperFrames" };

function Params({ params }: { params: Record<string, unknown> }) {
  const keys = Object.keys(params);
  if (!keys.length) return <p className="text-caption text-text-muted">Sin parámetros.</p>;
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Parámetros">
      {keys.map((k) => (
        <li key={k}>
          <Tag mono>{k}</Tag>
        </li>
      ))}
    </ul>
  );
}

export default function TemplatesPage() {
  const [tab, setTab] = useState<Tab>("generation");
  const { data, error, loading, retry } = useApi(api.templates, [], { key: "templates", refetchOnFocus: false });
  const gen = Object.entries(data?.generation ?? {});
  const ovl = Object.entries(data?.overlay ?? {});

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Plantillas"
        description={
          <>
            Plantillas aprobadas por el equipo. Los agentes solo rellenan sus parámetros: nunca editan grafos, cuerpos de API ni
            paneles. Aquí solo se consultan: una nueva se añade como carpeta en <code className="font-mono">workflows/</code> del
            repositorio.
          </>
        }
      />
      <FilterTabs
        label="Tipo de plantilla"
        value={tab}
        onChange={setTab}
        options={[
          { value: "generation", label: "Generación", count: data ? gen.length : undefined },
          { value: "overlay", label: "Grafismo", count: data ? ovl.length : undefined },
        ]}
      />
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar las plantillas" message={error.message} onRetry={retry} />
      ) : tab === "generation" ? (
        <Section
          id="gen"
          title="Generación"
          description="Un nombre lógico, una implementación por familia de proveedor (comfyui sirve para la GPU propia, ComfyUI remoto y RunPod)."
        >
          {gen.length === 0 ? (
            <EmptyState message="No hay plantillas de generación listas. Las añade el equipo técnico en el repositorio, junto con los pesos de la GPU." />
          ) : (
            <ul className="grid gap-4 md:grid-cols-2">
              {gen.map(([name, t]) => (
                <li key={name}>
                  <Card className="flex h-full flex-col gap-3 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex min-w-0 flex-col gap-1">
                        <h3 className="text-lead font-medium">{t.label || name}</h3>
                        {t.label && t.label !== name && <p className="font-mono text-caption text-text-muted">{name}</p>}
                      </div>
                      <Tag>{FAMILY_LABEL[t.family] ?? t.family}</Tag>
                    </div>
                    {t.description && <p className="text-text-muted">{t.description}</p>}
                    <dl className="grid grid-cols-2 gap-3">
                      <div>
                        <dt className="text-caption text-text-muted">Implementaciones</dt>
                        <dd className="font-mono text-caption">{t.implementations.join(", ")}</dd>
                      </div>
                      <div>
                        <dt className="text-caption text-text-muted">Proveedor preferido</dt>
                        <dd className="font-mono text-caption">{t.preferred_provider || "el por defecto"}</dd>
                      </div>
                    </dl>
                    <Params params={t.params} />
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </Section>
      ) : (
        <Section
          id="ovl"
          title="Grafismo"
          description="Capas con alfa (gfx.overlay) sincronizadas a la voz. Se componen sobre la base sin tocarla."
        >
          {ovl.length === 0 ? (
            <EmptyState message="No hay plantillas de grafismo." />
          ) : (
            <ul className="grid gap-4 md:grid-cols-2">
              {ovl.map(([name, t]) => (
                <li key={name}>
                  <Card className="flex h-full flex-col gap-3 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <h3 className="font-mono text-lead font-medium">{name}</h3>
                      <Tag>{ENGINE_LABEL[t.engine] ?? t.engine}</Tag>
                    </div>
                    {t.description && <p className="text-text-muted">{t.description}</p>}
                    <p className="font-mono text-caption text-text-muted">{t.path}</p>
                    <Params params={t.params} />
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
