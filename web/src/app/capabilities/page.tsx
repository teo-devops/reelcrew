"use client";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { capabilityLabel } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export default function CapabilitiesPage() {
  const { data, error, loading, retry } = useApi(api.capabilities, [], { key: "capabilities", refetchOnFocus: false });
  const caps = Object.entries(data ?? {});

  return (
    <AppShell>
      <PageHeader
        eyebrow="Sistema"
        title="Capacidades"
        description="La plataforma pide qué hacer (capacidad), nunca con qué herramienta. Cada capacidad tiene proveedores: dónde corre el job, si factura por uso y si está configurado en esta instalación."
      />
      <Card className="flex flex-col gap-2 p-4">
        <h2 className="text-lead font-medium">Cómo se elige el proveedor de un job</h2>
        <ol className="flex flex-wrap gap-2 text-caption text-text-muted">
          {["1 · explícito", "2 · campaña", "3 · rol", "4 · plantilla", "5 · por defecto"].map((s) => (
            <li key={s}>
              <Tag>{s}</Tag>
            </li>
          ))}
        </ol>
        <p className="text-caption text-text-muted">
          Siempre entre los configurados que implementan la plantilla. Uno de pago nunca se elige por defecto; el desborde
          solo salta desde una cola propia cuando ningún worker toma el job a tiempo.
        </p>
      </Card>
      {loading && !data ? (
        <LoadingState rows={6} />
      ) : error ? (
        <ErrorState title="No se pudieron cargar las capacidades" message={error.message} onRetry={retry} />
      ) : caps.length === 0 ? (
        <EmptyState message="No hay capacidades en config/capabilities.yaml." />
      ) : (
        caps.map(([id, c]) => (
          <Section
            key={id}
            id={`cap-${id.replace(".", "-")}`}
            title={capabilityLabel(id)}
            description={
              <>
                <span className="font-mono">{id}</span> · {c.description}
              </>
            }
          >
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Proveedor</TableHead>
                  <TableHead>Estado</TableHead>
                  <TableHead>Cola</TableHead>
                  <TableHead>Plantillas</TableHead>
                  <TableHead>Rol en la ruta</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {Object.entries(c.providers).map(([p, s]) => (
                  <TableRow key={p}>
                    <TableCell className="font-mono whitespace-nowrap">{p}</TableCell>
                    <TableCell>
                      {s.available ? (
                        <StatusBadge status="done">Configurado</StatusBadge>
                      ) : (
                        <span title={s.requires.length ? `Requiere: ${s.requires.join(", ")}` : undefined}>
                          <StatusBadge status="pending">No configurado</StatusBadge>
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-caption whitespace-nowrap">{s.queue}</TableCell>
                    <TableCell className="font-mono text-caption">{s.templates || "—"}</TableCell>
                    <TableCell>
                      <span className="flex flex-wrap gap-1">
                        {p === c.default_provider && <Tag>Por defecto</Tag>}
                        {c.overflow?.provider === p && <Tag>Desborde tras {c.overflow.after_s} s</Tag>}
                        {s.paid && <Tag>De pago</Tag>}
                        {!s.available && s.requires.length > 0 && <Tag mono>{s.requires.join(", ")}</Tag>}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        ))
      )}
    </AppShell>
  );
}
