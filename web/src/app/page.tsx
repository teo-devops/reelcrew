"use client";
import { Clapperboard, Lightbulb, type LucideIcon, Scissors } from "lucide-react";
import Link from "next/link";
import { AppShell, CREATE_HREF } from "@/components/studio/app-shell";
import { GateList } from "@/components/studio/gate-list";
import { NextStep } from "@/components/studio/guide";
import { Section } from "@/components/studio/page-header";
import { Slate } from "@/components/studio/slate";
import { StageTrack } from "@/components/studio/stage-track";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { ago, stageLabel } from "@/lib/format";
import type { CampaignRow } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const POLL_MS = 15_000;
const SHOW = 6;

/** Cómo empezar: cada atajo preselecciona lo que hará el estudio en el asistente (se puede cambiar). */
const INTENTS: { id: string; title: string; text: string; icon: LucideIcon }[] = [
  {
    id: "polish",
    title: "Pulir mi vídeo",
    text: "Ya lo tienes montado: subtítulos, color y sonido, sin tocar tus cortes.",
    icon: Scissors,
  },
  {
    id: "remix",
    title: "Reel nuevo con mi material",
    text: "Subes los clips; el estudio elige los mejores momentos, monta y rotula.",
    icon: Clapperboard,
  },
  {
    id: "idea",
    title: "Desde una idea",
    text: "Sin grabar nada: guion, voz en off, planos generados y portada.",
    icon: Lightbulb,
  },
];

function ProducingCard({ c }: { c: CampaignRow }) {
  const waiting = c.pending_gates > 0;
  return (
    <Card className="flex h-full gap-4 p-4">
      <Slate live={!waiting} label={`Vídeo «${c.title}» en producción`} className="w-16 shrink-0 self-start" />
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div className="flex flex-col gap-1">
          <h3 className="text-lead font-semibold">
            <Link href={`/campaigns/${encodeURIComponent(c.campaign_id)}`} className="hover:underline">
              {c.title}
            </Link>
          </h3>
          <p className="text-caption text-text-muted">
            {waiting ? "Te toca revisar" : `Ahora: ${stageLabel(c.stage).toLowerCase()}`}
            {c.videos > 1 && ` · ${c.videos} vídeos`}
          </p>
        </div>
        <StageTrack stage={c.stage} waiting={waiting} compact />
        {waiting && (
          <div>
            <StatusBadge status="awaiting_approval">
              {c.pending_gates} {c.pending_gates === 1 ? "revisión pendiente" : "revisiones pendientes"}
            </StatusBadge>
          </div>
        )}
      </div>
    </Card>
  );
}

export default function HomePage() {
  const campaigns = useApi(api.campaigns, [], { key: "campaigns", pollMs: POLL_MS });
  const inbox = useApi(() => api.inbox(), [], { key: "inbox:pending", pollMs: POLL_MS });
  const health = useApi(api.health, [], { key: "ops:health", refetchOnFocus: false });
  const reels = useApi(() => api.mockupSpec("instagram_reels"), [], { key: "mockup:instagram_reels", refetchOnFocus: false });

  const all = campaigns.data ?? [];
  const producing = all.filter((c) => c.temporal_status === "RUNNING");
  // Terminados de verdad: el flujo acaba también al cancelar o rechazar, pero eso no deja nada que descargar
  const finished = all
    .filter((c) => c.temporal_status === "COMPLETED" && (c.stage === "done" || c.stage === "completed"))
    .slice(0, SHOW);
  const pending = inbox.data ?? [];
  const failing = health.data?.counts.fail ?? 0;

  return (
    <AppShell>
      {/* Crear: lo primero que se ve es cómo empezar un vídeo y el formato con el que se trabaja */}
      <section aria-labelledby="crear-title" className="grid items-center gap-8 md:grid-cols-[minmax(0,1fr)_auto]">
        <div className="flex flex-col gap-6">
          <div className="flex flex-col gap-2">
            <h1 id="crear-title" className="text-display font-medium">
              Crear un vídeo
            </h1>
            <p className="max-w-prose text-lead text-text-muted">
              Elige cómo empezar. Te guío en cuatro pasos y el estudio hace el resto; tú solo revisas el plan y el
              resultado.
            </p>
          </div>
          <ul className="grid gap-3 lg:grid-cols-3">
            {INTENTS.map((it) => (
              <li key={it.id}>
                <Link
                  href={`${CREATE_HREF}?intent=${it.id}`}
                  className="group flex h-full flex-col gap-3 rounded-lg border border-border bg-surface p-4 transition-colors hover:border-primary"
                >
                  <it.icon aria-hidden className="size-5 text-primary" />
                  <span className="flex flex-col gap-1">
                    <span className="font-semibold text-text">{it.title}</span>
                    <span className="text-caption text-text-muted">{it.text}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
        <figure className="hidden flex-col items-center gap-2 md:flex">
          <Slate
            timecode="00:00:00:00"
            spec={reels.data}
            label="Lienzo vertical 9:16 con las zonas que tapa la interfaz de Instagram"
            className="w-44"
          />
          <figcaption className="max-w-44 text-center text-caption text-text-muted">
            Las zonas rayadas son lo que tapa la interfaz de la red: el estudio no pone ahí texto ni caras.
          </figcaption>
        </figure>
      </section>

      {failing > 0 && (
        <NextStep
          tone="info"
          title="Hay piezas de la plataforma que no responden"
          href="/health"
          action="Ver qué pasa"
        >
          Puede que los vídeos no avancen hasta que se arregle ({failing} {failing === 1 ? "comprobación" : "comprobaciones"} con fallo).
        </NextStep>
      )}

      {pending.length > 0 && (
        <NextStep
          title={pending.length === 1 ? "Te toca revisar algo" : `Te toca revisar ${pending.length} cosas`}
          href={pending.length === 1 ? `/gates/${encodeURIComponent(pending[0].id)}` : "/approvals"}
          action={pending.length === 1 ? "Revisar ahora" : "Ver lo pendiente"}
        >
          El estudio está esperando tu visto bueno para seguir.
        </NextStep>
      )}

      {pending.length > 0 && (
        <Section id="revisar" title="Por revisar">
          <GateList gates={pending.slice(0, SHOW)} />
        </Section>
      )}

      <Section
        id="produccion"
        title="En producción"
        action={
          <Link href="/campaigns" className="text-primary hover:underline">
            Todos mis vídeos
          </Link>
        }
      >
        {campaigns.loading && !campaigns.data ? (
          <LoadingState rows={2} />
        ) : campaigns.error && !campaigns.data ? (
          <ErrorState title="No se pudieron cargar tus vídeos" message={campaigns.error.message} onRetry={campaigns.retry} />
        ) : producing.length === 0 ? (
          <EmptyState message="Ningún vídeo en producción. Empieza uno arriba; si es tu primera vez, «Primeros pasos» te enseña lo que necesitas.">
            <Button asChild variant="secondary">
              <Link href="/start">Primeros pasos</Link>
            </Button>
          </EmptyState>
        ) : (
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {producing.slice(0, SHOW).map((c) => (
              <li key={c.campaign_id}>
                <ProducingCard c={c} />
              </li>
            ))}
          </ul>
        )}
      </Section>

      {finished.length > 0 && (
        <Section id="terminados" title="Terminados" description="Listos para descargar para cada red.">
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {finished.map((c) => (
              <li key={c.campaign_id}>
                <Card className="flex items-center justify-between gap-4 p-4">
                  <div className="flex min-w-0 flex-col gap-1">
                    <h3 className="truncate font-semibold">{c.title}</h3>
                    <p className="text-caption text-text-muted">Empezado {ago(c.created_at)}</p>
                  </div>
                  <Link
                    href={`/campaigns/${encodeURIComponent(c.campaign_id)}#resultado`}
                    className="shrink-0 text-primary hover:underline"
                  >
                    Ver y descargar
                  </Link>
                </Card>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </AppShell>
  );
}
