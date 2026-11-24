"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { use } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { PageHeader } from "@/components/studio/page-header";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { DraftTab } from "./draft-tab";
import { LabTab } from "./lab-tab";
import { OverviewTab } from "./overview-tab";

export default function VoicePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const search = useSearchParams();
  const { data, error, loading, retry } = useApi(() => api.voice(id), [id], { key: `voices:${id}` });
  const latest = data?.versions[0];

  return (
    <AppShell>
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/voices" className="hover:text-text">
          Voces
        </Link>{" "}
        / <span className="font-mono">{id}</span>
      </nav>
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error && !data ? (
        error instanceof ApiError && error.status === 404 ? (
          <ErrorState title="Voz no encontrada" message={`No hay ninguna voz con id ${id} en la biblioteca.`} />
        ) : (
          <ErrorState title="No se pudo cargar la voz" message={error.message} onRetry={retry} />
        )
      ) : data && latest ? (
        <>
          <PageHeader
            eyebrow="Biblioteca"
            title={latest.display_name || id}
            description={
              <span className="font-mono">
                {id} · v{latest.version} · {latest.accent} · {latest.model}
              </span>
            }
            actions={
              data.revoked ? (
                <StatusBadge status="rejected">Revocada</StatusBadge>
              ) : latest.consent ? (
                <StatusBadge status="done">Con consentimiento</StatusBadge>
              ) : (
                <StatusBadge status="failed">Sin consentimiento</StatusBadge>
              )
            }
          />
          {data.revoked && (
            <ErrorState
              title="Voz revocada: no se genera con ella"
              message={`${data.revoked.by} la revocó el ${new Date(data.revoked.at).toLocaleString("es-ES")}: ${data.revoked.reason}`}
            />
          )}
          <Tabs defaultValue={search.get("tab") ?? "resumen"}>
            <TabsList aria-label="Secciones de la voz">
              <TabsTrigger value="resumen">Resumen</TabsTrigger>
              <TabsTrigger value="laboratorio" disabled={Boolean(data.revoked)}>
                Laboratorio A/B
              </TabsTrigger>
              <TabsTrigger value="ajustes" disabled={Boolean(data.revoked)}>
                Léxico y presets
              </TabsTrigger>
            </TabsList>
            <TabsContent value="resumen">
              <OverviewTab voice={data} warnOnReference={search.get("avisos") === "1"} />
            </TabsContent>
            <TabsContent value="laboratorio">
              <LabTab voice={data} />
            </TabsContent>
            <TabsContent value="ajustes">
              <DraftTab voice={data} />
            </TabsContent>
          </Tabs>
        </>
      ) : null}
    </AppShell>
  );
}
