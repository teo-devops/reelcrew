"use client";
import Link from "next/link";
import { useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Card } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";
import { ago } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { NewSessionDialog } from "./new-session-dialog";

type Filter = "active" | "archived";

export default function PlaygroundPage() {
  const { data, error, loading, retry } = useApi(api.playgroundSessions, [], { key: "playground:sessions" });
  const [filter, setFilter] = useState<Filter>("active");
  const rows = (data ?? []).filter((s) => (filter === "archived" ? s.archived : !s.archived));
  const count = (f: Filter) => (data ?? []).filter((s) => (f === "archived" ? s.archived : !s.archived)).length;

  return (
    <AppShell>
      <PageHeader
        eyebrow="Producción"
        title="Playground"
        description="Prueba plantillas aprobadas de imagen, vídeo y voz, compara variantes, mira cómo quedan en el marco de cada red y promueve lo que valga a una campaña. Todo ocurre en tu rama de playground."
        actions={<NewSessionDialog />}
      />
      {loading && !data ? (
        <LoadingState rows={3} />
      ) : error && !data ? (
        error instanceof ApiError && error.status === 401 ? (
          <ErrorState
            title="Falta tu nombre"
            message="Tu playground es la rama playground-<tu nombre>. Crea una sesión con «Nueva sesión» e indica tu nombre."
          />
        ) : (
          <ErrorState title="No se pudieron listar las sesiones" message={error.message} onRetry={retry} />
        )
      ) : (
        <>
          <FilterTabs
            label="Estado de las sesiones"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "active", label: "Activas", count: count("active") },
              { value: "archived", label: "Archivadas", count: count("archived") },
            ]}
          />
          {!rows.length ? (
            <EmptyState
              message={
                filter === "archived" ? "No hay sesiones archivadas." : "Aún no tienes sesiones. Crea una con «Nueva sesión»."
              }
            />
          ) : (
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {rows.map((s) => (
                <li key={s.sid}>
                  <Card className="flex h-full flex-col gap-3 p-4">
                    <div className="flex min-w-0 flex-col gap-1">
                      <h2 className="text-lead font-medium">
                        <Link href={`/playground/${encodeURIComponent(s.sid)}`} className="hover:underline">
                          {s.title}
                        </Link>
                      </h2>
                      <p className="font-mono text-caption text-text-muted">
                        {s.sid} · {ago(s.created)}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Tag>{s.runs} runs</Tag>
                      <Tag>{s.mockups} mockups</Tag>
                    </div>
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </AppShell>
  );
}
