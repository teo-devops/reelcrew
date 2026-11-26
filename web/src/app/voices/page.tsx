"use client";
import Link from "next/link";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { NewVoiceDialog } from "./new-voice-dialog";

export default function VoicesPage() {
  const { data, error, loading, retry } = useApi(api.voices, [], { key: "voices", refetchOnFocus: false });

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Voces"
        description="Voces en español e inglés que el voice-artist usa en las locuciones (capacidad gen.voice). Regístralas aquí, pruébalas en su laboratorio A/B y publica versiones con presets y léxico afinados."
        actions={<NewVoiceDialog />}
      />
      {loading && !data ? (
        <LoadingState rows={3} />
      ) : error ? (
        <ErrorState title="No se pudo leer la biblioteca de voces" message={error.message} onRetry={retry} />
      ) : !data?.length ? (
        <EmptyState message="No hay voces registradas. Usa «Nueva voz» con una grabación de referencia de 10-30 s." />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((v) => (
            <li key={v.id}>
              <Card className="flex h-full flex-col gap-3 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 flex-col gap-1">
                    <h2 className="text-lead font-medium">
                      <Link href={`/voices/${encodeURIComponent(v.id)}`} className="hover:underline">
                        {v.display_name}
                      </Link>
                    </h2>
                    <p className="font-mono text-caption text-text-muted">
                      {v.id} · v{v.version}
                    </p>
                  </div>
                  {v.error ? (
                    <StatusBadge status="failed">No usable</StatusBadge>
                  ) : v.consent ? (
                    <StatusBadge status="done">Con consentimiento</StatusBadge>
                  ) : (
                    <StatusBadge status="pending">Sin documento</StatusBadge>
                  )}
                </div>
                {v.error ? (
                  <p className="text-caption text-danger">{v.error}</p>
                ) : (
                  <dl className="grid grid-cols-2 gap-3">
                    <div>
                      <dt className="text-caption text-text-muted">Acento</dt>
                      <dd>{v.accent || "—"}</dd>
                    </div>
                    <div>
                      <dt className="text-caption text-text-muted">Titular</dt>
                      <dd>{v.owner || "—"}</dd>
                    </div>
                  </dl>
                )}
                {v.lexicon_terms > 0 && (
                  <div>
                    <Tag>{v.lexicon_terms} términos de léxico</Tag>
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
