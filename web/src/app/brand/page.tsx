"use client";
import { AppShell } from "@/components/studio/app-shell";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const MOTION_UNIT: [RegExp, string][] = [
  [/_ms$/, "ms"],
  [/_px$/, "px"],
  [/_s$/, "s"],
];
const unit = (k: string) => MOTION_UNIT.find(([re]) => re.test(k))?.[1] ?? "";

export default function BrandPage() {
  const { data, error, loading, retry } = useApi(api.brandKits, [], { key: "brand-kits", refetchOnFocus: false });

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Marca"
        description="Brand kits: fuente única de colores, tipografías y movimiento para grafismo, miniaturas y QA de marca. Se editan en config/brand."
      />
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar los brand kits" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="No hay brand kits en config/brand." />
      ) : (
        data.map((kit) => (
          <Section key={kit.id} id={`kit-${kit.id}`} title={kit.name} description={<span className="font-mono">{kit.id}</span>}>
            <Card className="flex flex-col gap-6">
              <div className="flex flex-col gap-3">
                <h3 className="text-lead font-medium">Colores</h3>
                <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {Object.entries(kit.colors).map(([name, hex]) => (
                    <li key={name} className="flex flex-col gap-2">
                      {/* La muestra es el dato (el color del kit), no un estilo de la web */}
                      <span
                        aria-hidden
                        className="h-14 rounded-md border border-border"
                        style={{ background: hex }}
                      />
                      <span className="flex flex-col">
                        <span className="text-caption font-medium">{name}</span>
                        <span className="font-mono text-caption text-text-muted">{hex}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="grid gap-6 md:grid-cols-2">
                <div className="flex flex-col gap-3">
                  <h3 className="text-lead font-medium">Tipografías</h3>
                  <dl className="grid grid-cols-2 gap-3">
                    {Object.entries(kit.fonts).map(([role, font]) => (
                      <div key={role}>
                        <dt className="text-caption text-text-muted">{role}</dt>
                        <dd>{String(font)}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
                <div className="flex flex-col gap-3">
                  <h3 className="text-lead font-medium">Movimiento</h3>
                  <dl className="grid grid-cols-2 gap-3">
                    {Object.entries(kit.motion).map(([k, v]) => (
                      <div key={k}>
                        <dt className="font-mono text-caption text-text-muted">{k}</dt>
                        <dd className="tabular-nums">
                          {String(v)} {unit(k)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              </div>
            </Card>
          </Section>
        ))
      )}
    </AppShell>
  );
}
