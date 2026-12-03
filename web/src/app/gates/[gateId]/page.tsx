"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { GateDecision } from "@/components/studio/gate-decision";
import { Tag } from "@/components/studio/layer-badge";
import { MediaPreview } from "@/components/studio/media-preview";
import { PageHeader } from "@/components/studio/page-header";
import { PhoneMockup } from "@/components/studio/phone-mockup";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StyleMatch } from "@/components/studio/style-match";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";
import {
  ago,
  dateTime,
  deliverableLabel,
  deliverableWork,
  GATE_KIND_LABEL,
  kitsuProjectUrl,
  platformLabel,
  revisionLabel,
  treatmentsLine,
  usd,
} from "@/lib/format";
import type { AssetRef, CampaignStatus, CreativePlan, DeliverableSpec, Gate, QAReport, VideoTopic } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { Criteria, DecideBar, GATE_PURPOSE, WhatToCheck } from "./review-guide";

const DECISION_LABEL: Record<string, string> = {
  approved: "aprobado",
  rejected: "con cambios pedidos",
  timeout: "caducado sin respuesta",
  pending: "pendiente",
};

function gateTitle(g: Gate) {
  return g.kind === "task" ? g.title : GATE_KIND_LABEL[g.kind];
}

function Outputs({ outputs }: { outputs: AssetRef[] }) {
  if (!outputs.length) return <EmptyState message="La tarea no dejó ficheros." />;
  return (
    <ul className="flex flex-col gap-4">
      {outputs.map((o) => (
        <li key={o.path}>
          <MediaPreview asset={o} />
        </li>
      ))}
    </ul>
  );
}

function PlanReview({ plan, videos }: { plan: CreativePlan; videos: VideoTopic[] }) {
  return (
    <div className="flex flex-col gap-6">
      <dl className="grid gap-4 md:grid-cols-2">
        {[
          ["Concepto", plan.concept],
          ["Mensaje clave", plan.key_message],
          ["Look", plan.look_and_feel],
          ["Sonido", plan.sound_direction],
        ].map(([k, v]) => (
          <div key={k}>
            <dt className="text-caption text-text-muted">{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {videos.map((v) => (
        <div key={v.id} className="flex flex-col gap-2">
          <h3 className="text-lead font-medium">{v.topic}</h3>
          {v.treatments && <p className="text-caption text-text-muted">{treatmentsLine(v.treatments)}</p>}
          <ul className="flex flex-col gap-2">
            {plan.deliverables
              .filter((d) => (videos.some((x) => x.id === d.video_id) ? d.video_id : videos[0]?.id) === v.id)
              .map((d) => (
                <li key={d.id} className="flex flex-col gap-1">
                  <div>
                    <span className="font-medium">{deliverableLabel(d)}</span>
                    {d.hook && <span className="text-text-muted"> — hook: {d.hook}</span>}
                  </div>
                  <ul className="flex flex-wrap gap-1" aria-label="Qué lleva este entregable">
                    {deliverableWork(d).map((w) => (
                      <li key={w}>
                        <Tag>{w}</Tag>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
          </ul>
        </div>
      ))}
      {plan.risks.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-lead font-medium">Riesgos</h3>
          <ul className="list-disc pl-6">
            {plan.risks.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

type FinalItem = {
  deliverable_id: string;
  video_id: string;
  platform: string;
  name: string;
  qa: QAReport | null;
  outputs: AssetRef[];
};

/** Resultado de QA, escrito igual que en la página de Campaña. */
function QaResult({ qa }: { qa: QAReport | null }) {
  if (!qa) return null;
  return (
    <div className="flex flex-col gap-1">
      <p className="font-medium">{qa.passed ? "Control de calidad superado" : "Control de calidad no superado"}</p>
      {qa.blocking_issues.length > 0 && (
        <ul className="list-disc pl-6 text-text-muted">
          {qa.blocking_issues.map((b, i) => (
            <li key={i}>{b}</li>
          ))}
        </ul>
      )}
      <StyleMatch qa={qa} />
    </div>
  );
}

function FinalReview({
  approved,
  failed,
  videos,
  specs,
  kitsu,
}: {
  approved: FinalItem[];
  failed: string[];
  videos: VideoTopic[];
  specs: Record<string, DeliverableSpec>;
  kitsu: string;
}) {
  const label = (id: string, platform?: string) =>
    specs[id] ? deliverableLabel(specs[id]) : platform ? platformLabel(platform) : id;
  return (
    <div className="flex flex-col gap-4">
      <ul className="flex flex-col divide-y divide-border">
        {approved.map((d) => (
          <li key={d.deliverable_id} className="flex flex-col gap-2 py-3">
            <h3 className="text-lead font-medium">
              {label(d.deliverable_id, d.platform)}
              <span className="text-body font-normal text-text-muted">
                {" "}
                · {videos.find((v) => v.id === d.video_id)?.topic ?? d.video_id}
              </span>
            </h3>
            {d.name && <p className="text-text-muted">{d.name}</p>}
            <QaResult qa={d.qa} />
            <Outputs outputs={(d.outputs ?? []).slice(-1)} />
          </li>
        ))}
      </ul>
      {failed.length > 0 && (
        <p className="text-text-muted">Sin entregar (fallaron): {failed.map((f) => label(f)).join(", ")}</p>
      )}
      {kitsu && (
        <p>
          <a href={kitsu} target="_blank" rel="noreferrer" className="text-primary hover:underline">
            Revisar en Kitsu<span className="sr-only"> (se abre en otra pestaña)</span>
          </a>
        </p>
      )}
    </div>
  );
}

export default function GatePage({ params }: { params: Promise<{ gateId: string }> }) {
  const { gateId } = use(params);
  const id = decodeURIComponent(gateId);
  const router = useRouter();
  const gate = useApi(() => api.gate(id), [id]);
  const g = gate.data;
  const campaign = useApi<CampaignStatus | undefined>(
    () => (g ? api.campaign(g.campaign_id) : Promise.resolve(undefined)),
    [g?.campaign_id],
  );
  // Para enlazar el proyecto de Kitsu en la revisión final: sale de las tareas de Kitsu de la campaña
  const campaignGates = useApi(
    () => (g?.kind === "final-review" ? api.campaignGates(g.campaign_id) : Promise.resolve({ gates: [] as Gate[] })),
    [g?.campaign_id, g?.kind],
  );

  // El vídeo que se revisa, en el marco de su red: la salida de la tarea o la última del primer entregable aprobado
  const finalItems = (g?.kind === "final-review" ? ((g.payload.approved as FinalItem[] | undefined) ?? []) : []);
  const preview: AssetRef | undefined =
    g?.kind === "task"
      ? ((g.payload.outputs as AssetRef[] | undefined) ?? []).find((o) => o.kind === "video" && o.url)
      : finalItems.flatMap((d) => (d.outputs ?? []).slice(-1)).find((o) => o.kind === "video" && o.url);
  const previewPlatform =
    g?.kind === "final-review"
      ? finalItems[0]?.platform
      : Object.values(campaign.data?.children_status ?? {})
          .flatMap((s) => ("deliverable" in s && s.deliverable ? [s.deliverable] : []))
          .find((d) => d.id === g?.deliverable_id)?.platform;
  // En las tareas la red sale de la campaña: se espera a tenerla para no pintar un marco y cambiarlo después
  const platformKnown = g?.kind === "final-review" || campaign.data !== undefined || campaign.error !== undefined;
  const platform = preview && platformKnown ? previewPlatform || "instagram_reels" : "";
  const spec = useApi(() => (platform ? api.mockupSpec(platform) : Promise.resolve(undefined)), [platform], {
    key: `mockup:${platform || "none"}`,
    refetchOnFocus: false,
  });

  if (gate.loading && !g) {
    return (
      <AppShell>
        <LoadingState rows={6} />
      </AppShell>
    );
  }
  if (gate.error || !g) {
    const notFound = gate.error instanceof ApiError && gate.error.status === 404;
    return (
      <AppShell>
        {notFound ? (
          <ErrorState title="Revisión no encontrada" message={`No hay ninguna revisión con id ${id}. Puede que ya esté resuelta.`} />
        ) : (
          <ErrorState title="No se pudo cargar la revisión" message={gate.error?.message} onRetry={gate.retry} />
        )}
      </AppShell>
    );
  }

  const c = campaign.data;
  const videos = c?.videos ?? ((g.payload.videos as VideoTopic[] | undefined) ?? []);
  const video = videos.find((v) => v.id === g.video_id);
  const specs: Record<string, DeliverableSpec> = Object.fromEntries(
    Object.values(c?.children_status ?? {})
      .flatMap((s) => ("deliverable" in s && s.deliverable ? [s.deliverable] : []))
      .map((d) => [d.id, d]),
  );
  const dlvSpec = specs[g.deliverable_id] ?? null;
  const campaignHref = `/campaigns/${encodeURIComponent(g.campaign_id)}`;

  return (
    <AppShell>
      <nav aria-label="Miga de pan">
        <ol className="flex flex-wrap items-center gap-2 text-caption text-text-muted">
          <li>
            <Link href={campaignHref} className="text-primary hover:underline">
              {c?.title || g.campaign_id}
            </Link>
          </li>
          {g.video_id && (
            <li className="flex items-center gap-2" aria-current={g.deliverable_id ? undefined : "page"}>
              <span aria-hidden>›</span>
              {video?.topic ?? g.video_id}
            </li>
          )}
          {g.deliverable_id && (
            <li className="flex items-center gap-2" aria-current="page">
              <span aria-hidden>›</span>
              {dlvSpec ? deliverableLabel(dlvSpec) : g.deliverable_id}
            </li>
          )}
        </ol>
      </nav>

      <PageHeader eyebrow="Estudio" title={gateTitle(g)} description={GATE_PURPOSE[g.kind]} />
      {campaign.error && (
        <ErrorState
          title="No se pudieron cargar los datos de la campaña"
          message="Se muestran los identificadores en lugar de los nombres."
          onRetry={campaign.retry}
        />
      )}

      <div className={preview && spec.data ? "grid gap-8 lg:grid-cols-[var(--layout-mockup)_minmax(0,1fr)]" : ""}>
      {preview && spec.data && (
        // El vídeo en el marco de la red, fijo mientras se lee lo demás: así se ve lo que tapa la interfaz.
        // En pantallas pequeñas no hace falta: el vídeo ya está en «Qué revisar» y la pantalla es el móvil.
        <div className="hidden lg:block">
          <div className="sticky top-8">
            <PhoneMockup spec={spec.data} base={preview} />
          </div>
        </div>
      )}
      <div className="flex min-w-0 flex-col gap-8">
      <WhatToCheck kind={g.kind} hasCriteria={g.acceptance_criteria.length > 0} />
      <Card className="flex flex-col gap-4">
        <h2 className="text-section font-medium">Qué revisar</h2>
        {g.kind === "creative-plan" && g.payload.plan ? (
          <PlanReview plan={g.payload.plan as CreativePlan} videos={videos} />
        ) : g.kind === "final-review" ? (
          <FinalReview
            approved={(g.payload.approved as FinalItem[]) ?? []}
            failed={(g.payload.failed as string[]) ?? []}
            videos={videos}
            specs={specs}
            kitsu={kitsuProjectUrl((campaignGates.data?.gates ?? []).map((x) => x.kitsu_url).filter(Boolean))}
          />
        ) : g.kind === "resolve-session" ? (
          <div className="flex flex-col gap-3">
            <p>
              El montaje está abierto en Resolve: proyecto <span className="font-mono">{String(g.payload.project ?? "—")}</span>,
              timeline <span className="font-mono">{String(g.payload.timeline ?? "—")}</span>
              {Array.isArray(g.payload.size) && g.payload.fps != null && ` (${(g.payload.size as number[]).join("×")} a ${g.payload.fps} fps)`}. Ajusta
              color y mezcla con el agente en la estación con Resolve:
            </p>
            <pre className="overflow-x-auto rounded-md bg-surface-muted p-3 font-mono text-caption">{String(g.payload.command ?? "")}</pre>
            <p className="text-text-muted">
              Caduca {dateTime(g.payload.expires_at as string | undefined)} ({ago(g.payload.expires_at as string | undefined)}); después se entrega el
              master sin Resolve, que ya existe. El grafismo se añade como capa al renderizar.
            </p>
            {Array.isArray(g.payload.notes) && g.payload.notes.length > 0 && (
              <ul className="list-disc pl-6">
                {(g.payload.notes as string[]).map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            )}
            {Array.isArray(g.payload.problems) && g.payload.problems.length > 0 && (
              <div className="flex flex-col gap-1">
                <p className="font-medium">La revisión anterior no cumplió</p>
                <ul className="list-disc pl-6 text-text-muted">
                  {(g.payload.problems as string[]).map((p, i) => (
                    <li key={i}>{p}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : g.kind === "budget" ? (
          <div className="flex flex-col gap-3">
            <p>
              Este entregable ha gastado {usd(Number(g.payload.spent_usd ?? 0))} de su parte del presupuesto (
              {usd(Number(g.payload.budget_usd ?? 0))}). Ampliar le da otros {usd(Number(g.payload.extend_by_usd ?? 0))};
              parar lo deja sin terminar.
            </p>
            {Array.isArray(g.payload.pending_tasks) && g.payload.pending_tasks.length > 0 && (
              <p className="text-text-muted">
                Tareas pendientes: <span className="font-mono">{(g.payload.pending_tasks as string[]).join(", ")}</span>
              </p>
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            {g.kind === "task-failed" && (
              <p className="text-text-muted">
                La tarea falló tras sus reintentos automáticos.{" "}
                {g.payload.can_skip === true
                  ? "Nada depende de ella: puedes saltarla."
                  : ((g.payload.dependents as string[]) ?? []).length
                    ? `No se puede saltar: dependen de ella ${((g.payload.dependents as string[]) ?? []).join(", ")}.`
                    : "No se puede saltar."}
              </p>
            )}
            {typeof g.payload.summary === "string" && <p>{g.payload.summary}</p>}
            <Outputs outputs={(g.payload.outputs as AssetRef[]) ?? []} />
          </div>
        )}
      </Card>

      <Criteria key={g.id} items={g.acceptance_criteria} />

      {g.history.length > 0 && (
        <section aria-labelledby="history-title" className="flex flex-col gap-2">
          <h2 id="history-title" className="text-section font-medium">
            Revisiones anteriores
          </h2>
          <ol className="flex flex-col gap-3">
            {g.history.map((h) => (
              <li key={h.id} className="rounded-md border border-border bg-surface p-3">
                <p className="text-caption text-text-muted">
                  Revisión {revisionLabel(h.id)} · {DECISION_LABEL[h.status] ?? h.status}
                  {h.decided_by && h.status !== "timeout" && ` por ${h.decided_by}`}
                </p>
                {h.notes && <p>{h.notes}</p>}
              </li>
            ))}
          </ol>
        </section>
      )}

      {g.status === "pending" && <DecideBar target="decidir" />}
      <section id="decidir" aria-labelledby="decision-title" className="flex scroll-mt-8 flex-col gap-4">
        <h2 id="decision-title" className="text-section font-medium">
          Decisión
        </h2>
        {g.status !== "pending" ? (
          <p role="status" className="rounded-md border border-border bg-surface p-4">
            {g.status === "rejected"
              ? `Se pidieron cambios${g.decided_by ? ` (${g.decided_by})` : ""}.`
              : `Ya está ${DECISION_LABEL[g.status] ?? g.status}${g.decided_by && g.status !== "timeout" ? ` por ${g.decided_by}` : ""}.`}
            {g.notes && ` Notas: ${g.notes}`}
          </p>
        ) : g.review_in === "kitsu" ? (
          <div className="flex flex-col gap-3 rounded-md border border-border bg-surface p-4">
            <p>Se revisa en Kitsu: ahí puedes anotar el vídeo por fotograma. Done aprueba; Retake con un comentario pide cambios.</p>
            {g.kitsu_url && (
              <div>
                <Button asChild>
                  <a href={g.kitsu_url} target="_blank" rel="noreferrer">
                    Revisar en Kitsu<span className="sr-only"> (se abre en otra pestaña)</span>
                  </a>
                </Button>
              </div>
            )}
          </div>
        ) : (
          <Card>
            <GateDecision
              gateId={g.id}
              kind={g.kind}
              canSkip={g.payload.can_skip === true}
              onDecided={(_, decision) => router.push(`${campaignHref}?decision=${encodeURIComponent(decision)}`)}
              onStale={gate.retry}
            />
          </Card>
        )}
      </section>
      </div>
      </div>
    </AppShell>
  );
}
