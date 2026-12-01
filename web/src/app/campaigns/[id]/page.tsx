"use client";
import { Download } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { use, useCallback, useEffect, useRef } from "react";
import { AgentActivity } from "@/components/studio/agent-activity";
import { AppShell } from "@/components/studio/app-shell";
import { PageHeader } from "@/components/studio/page-header";
import { MediaPreview } from "@/components/studio/media-preview";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StyleMatch } from "@/components/studio/style-match";
import { StatusBadge } from "@/components/studio/status-badge";
import { TaskDag } from "@/components/studio/task-dag";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";
import { deliverableLabel, GATE_KIND_LABEL, kitsuProjectUrl, platformLabel, stageLabel, treatmentsLine, usd } from "@/lib/format";
import type { AssetRef, CampaignResult, CampaignStatus, Gate, PublishPackage, StatusView } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { CampaignControl } from "./campaign-control";
import { nowDoing, ProductionScene } from "./production-scene";

const LANGUAGE_LABEL: Record<string, string> = { es: "Español", en: "English" };

const POLL_MS = 10_000; // si el stream cae, se sondea

const TOOL_LINKS: { key: keyof CampaignStatus["links"]; label: string }[] = [
  { key: "temporal", label: "Temporal" },
  { key: "langfuse", label: "Traza en Langfuse" },
  { key: "lakefs", label: "Rama en lakeFS" },
];

function isView(s: StatusView | { error: string }): s is StatusView {
  return !("error" in s);
}

/** Paquete de publicación: una fila por variante (medidas, recomendada, descarga) y la guía de subida. */
function PublishBlock({ pkg }: { pkg: PublishPackage }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="font-medium">Publicar en {pkg.network}</p>
      <ul className="flex flex-col gap-3">
        {pkg.variants.map((v) => (
          <li key={v.id} className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">{v.label || v.id}</span>
              {!v.path ? (
                <StatusBadge status="skipped" />
              ) : (v.problems?.length ?? 0) > 0 ? (
                <StatusBadge status="failed">Con problemas</StatusBadge>
              ) : v.id === pkg.recommended ? (
                <StatusBadge status="done">Recomendada</StatusBadge>
              ) : null}
            </div>
            {v.why && <p className="text-text-muted">{v.why}</p>}
            {v.path ? (
              <>
                <p className="text-caption text-text-muted tabular-nums">
                  {v.width}×{v.height} · {v.fps} fps · {v.codec} · {v.video_mbps} Mb/s · {v.size_mb} MB
                </p>
                {(v.problems?.length ?? 0) > 0 && (
                  <ul className="list-disc pl-6 text-text-muted">
                    {v.problems!.map((p, i) => (
                      <li key={i}>{p}</li>
                    ))}
                  </ul>
                )}
                {v.file?.url && (
                  <a
                    href={v.file.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex w-fit items-center gap-2 text-caption text-primary hover:underline"
                  >
                    <Download className="size-4" aria-hidden />
                    Descargar {v.label || v.id}
                    <span className="sr-only"> (se abre en otra pestaña)</span>
                  </a>
                )}
              </>
            ) : (
              <p className="text-caption text-text-muted">{v.skipped}</p>
            )}
          </li>
        ))}
      </ul>
      {pkg.guide.length > 0 && (
        <div className="flex flex-col gap-1">
          <p className="font-medium">Cómo subirlo</p>
          <ol className="list-decimal pl-6 text-text-muted">
            {pkg.guide.map((g, i) => (
              <li key={i}>{g}</li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

/** Lo que se publica de un entregable aprobado (gold): el master para ver y descargar, subtítulos y copy. */
function DeliverableResult({ result }: { result: CampaignResult | null }) {
  if (!result) return null;
  const { master, captions, copy } = result.final;
  const files = [captions, copy].filter((a): a is AssetRef => Boolean(a));
  return (
    <div className="flex flex-col gap-3">
      <p className="font-medium">Listo para publicar</p>
      {master ? (
        <div className="flex flex-col gap-2">
          <MediaPreview asset={master} />
          {!result.publish?.variants.some((v) => v.file?.url) && master.url && (
            <a
              href={master.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex w-fit items-center gap-2 text-caption text-primary hover:underline"
            >
              <Download className="size-4" aria-hidden />
              Abrir el master para descargarlo
              <span className="sr-only"> (se abre en otra pestaña)</span>
            </a>
          )}
        </div>
      ) : (
        <p className="text-caption text-text-muted">El entregable está aprobado, pero entre sus ficheros no hay un master.</p>
      )}
      {result.publish && <PublishBlock pkg={result.publish} />}
      {files.length > 0 && (
        <ul className="flex flex-col gap-4">
          {files.map((a) => (
            <li key={a.path}>
              <MediaPreview asset={a} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function CampaignPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const decision = useSearchParams().get("decision"); // confirmación al volver de un gate
  const status = useApi(() => api.campaign(id), [id]);
  const gates = useApi(() => api.campaignGates(id), [id]);
  const results = useApi(() => api.campaignResults(id), [id]); // entregables en gold: master, subtítulos y copy
  const voices = useApi(api.voices, [], { key: "voices", refetchOnFocus: false }); // nombre de la voz de cada vídeo (sin lakeFS se queda el id)
  const firstPlatform = status.data?.videos[0]?.platforms?.[0] ?? "instagram_reels";
  const spec = useApi(() => api.mockupSpec(firstPlatform), [firstPlatform], {
    key: `mockup:${firstPlatform}`,
    refetchOnFocus: false,
  });
  const lastSnapshot = useRef(0);
  const voiceName = (vid: string) => voices.data?.find((x) => x.id === vid && !x.error)?.display_name || vid;
  const pendingKey = useRef("");

  // El stream entrega snapshots de estado: refresca sin recargar y vuelve a pedir los gates si cambian.
  const onSnapshot = useCallback(
    (s: CampaignStatus) => {
      lastSnapshot.current = Date.now();
      status.setData(s);
    },
    [status.setData], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const data = status.data;
  const allPending = data
    ? [...data.pending_gates, ...Object.values(data.children_status).flatMap((c) => (isView(c) ? c.pending_gates : []))]
    : [];
  const key = allPending.sort().join("|");
  useEffect(() => {
    if (data && key !== pendingKey.current) {
      pendingKey.current = key;
      void gates.retry();
    }
  }, [key, data]); // eslint-disable-line react-hooks/exhaustive-deps

  // Los resultados se promueven al final de la campaña: se vuelven a pedir solo cuando la etapa CAMBIA a "done"
  // (al abrir una campaña ya terminada basta la petición inicial).
  const stage = data?.stage;
  const prevStage = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (stage === "done" && prevStage.current !== undefined && prevStage.current !== "done") void results.retry();
    prevStage.current = stage;
  }, [stage]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const t = setInterval(() => {
      if (Date.now() - lastSnapshot.current > POLL_MS * 1.5) void status.retry();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [status.retry]); // eslint-disable-line react-hooks/exhaustive-deps

  if (status.loading && !data) {
    return (
      <AppShell>
        <LoadingState rows={6} />
      </AppShell>
    );
  }
  if (status.error && !data) {
    const notFound = status.error instanceof ApiError && status.error.status === 404;
    return (
      <AppShell>
        {notFound ? (
          <ErrorState title="No encontramos este vídeo" message={`No hay ningún vídeo con id ${id}. Puede que se haya borrado o que el enlace esté mal.`} />
        ) : (
          <ErrorState title="No se pudo cargar la campaña" message={status.error.message} onRetry={status.retry} />
        )}
      </AppShell>
    );
  }
  if (!data) return null;
  const running = data.temporal_status === "RUNNING";

  const pending: Gate[] = (gates.data?.gates ?? []).filter((g) => g.status === "pending");
  const childEntries = Object.entries(data.children_status);
  const children = childEntries.map(([, c]) => c).filter(isView);
  const brokenChildren = childEntries.filter(([, c]) => !isView(c)).map(([cid]) => cid);
  const kitsuProject = kitsuProjectUrl((gates.data?.gates ?? []).map((g) => g.kitsu_url).filter(Boolean));
  const deliverableOf = (dlvId: string) => children.find((c) => c.deliverable?.id === dlvId)?.deliverable ?? null;
  const resultOf = (dlvId: string) => results.data?.results.find((r) => r.deliverable_id === dlvId) ?? null;
  /** Qué vídeo y qué entregable es una revisión, en palabras (importa cuando la campaña tiene varios vídeos). */
  const contextOf = (g: Gate) => {
    const dlv = g.deliverable_id ? deliverableOf(g.deliverable_id) : null;
    return [
      g.video_id && (data.videos.find((v) => v.id === g.video_id)?.topic ?? g.video_id),
      g.deliverable_id && (dlv ? deliverableLabel(dlv) : g.deliverable_id),
    ]
      .filter(Boolean)
      .join(" · ");
  };

  return (
    <AppShell aside={<AgentActivity campaignId={id} onSnapshot={onSnapshot} />}>
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/campaigns" className="hover:text-text">
          Mis vídeos
        </Link>{" "}
        / <span className="font-mono">{id}</span>
      </nav>
      <PageHeader
        eyebrow="Estudio"
        title={data.title || id}
        description={
          data.cancelled
            ? "Cancelada"
            : data.paused
              ? `En pausa · ${stageLabel(data.stage)}`
              : `${data.videos.length === 1 ? "1 vídeo" : `${data.videos.length} vídeos`} · ${stageLabel(data.stage)}`
        }
        actions={
          running && !data.cancelled ? (
            <CampaignControl campaignId={id} paused={Boolean(data.paused)} onChanged={() => void status.retry()} />
          ) : undefined
        }
      />
      {decision && (
        <p role="status" className="rounded-md border border-border bg-surface p-4">
          Decisión enviada: {decision}. El agente continúa con ella.
        </p>
      )}
      {status.error && (
        <ErrorState
          title="No se pudo actualizar el estado"
          message={`Se muestran los últimos datos recibidos. ${status.error.message}`}
          onRetry={status.retry}
        />
      )}

      <ProductionScene
        stage={data.stage}
        running={running}
        paused={Boolean(data.paused)}
        cancelled={Boolean(data.cancelled)}
        pending={pending}
        pendingContext={pending[0] ? contextOf(pending[0]) : undefined}
        loadingGates={gates.loading && !gates.data}
        master={results.data?.results[0]?.final.master}
        spec={spec.data}
        doing={nowDoing(children, data.stage)}
      />

      {(pending.length > 1 || gates.error || pending.some((g) => g.review_in === "kitsu")) && (
      <section aria-labelledby="pending-title" className="flex flex-col gap-3">
        <h2 id="pending-title" className="text-section font-medium">
          Por revisar
        </h2>
        {gates.error ? (
          <ErrorState title="No se pudieron cargar las revisiones" message={gates.error.message} onRetry={gates.retry} />
        ) : (
          <ul className="flex flex-col divide-y divide-border rounded-lg border border-border bg-surface">
            {pending.map((g) => {
              const dlv = g.deliverable_id ? deliverableOf(g.deliverable_id) : null;
              const where = [
                g.video_id && (data.videos.find((v) => v.id === g.video_id)?.topic ?? g.video_id),
                g.deliverable_id && (dlv ? deliverableLabel(dlv) : g.deliverable_id),
                g.review_in === "kitsu" ? "se revisa en Kitsu" : "se revisa aquí",
              ].filter(Boolean);
              return (
              <li key={g.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="font-medium">{g.kind === "task" ? g.title : GATE_KIND_LABEL[g.kind]}</span>
                  <span className="text-caption text-text-muted">{where.join(" · ")}</span>
                </div>
                {g.review_in === "kitsu" && g.kitsu_url ? (
                  <Button asChild variant="secondary" size="sm">
                    <a href={g.kitsu_url} target="_blank" rel="noreferrer">
                      Revisar en Kitsu<span className="sr-only"> (se abre en otra pestaña)</span>
                    </a>
                  </Button>
                ) : (
                  <Button asChild size="sm">
                    <Link href={`/gates/${encodeURIComponent(g.id)}`}>Revisar</Link>
                  </Button>
                )}
              </li>
              );
            })}
          </ul>
        )}
      </section>
      )}

      {data.creative_plan && (
        <Card className="flex flex-col gap-3">
          <h2 className="text-section font-medium">Plan creativo</h2>
          <details>
            <summary className="cursor-pointer text-primary">Ver concepto y mensaje clave</summary>
            <dl className="mt-4 flex flex-col gap-3">
              <div>
                <dt className="text-caption text-text-muted">Concepto</dt>
                <dd>{data.creative_plan.concept}</dd>
              </div>
              <div>
                <dt className="text-caption text-text-muted">Mensaje clave</dt>
                <dd>{data.creative_plan.key_message}</dd>
              </div>
            </dl>
          </details>
        </Card>
      )}

      {data.stage === "done" && results.error && (
        <ErrorState
          title="No se pudieron cargar los resultados aprobados"
          message={results.error.message}
          onRetry={results.retry}
        />
      )}

      <div id="resultado" className="flex scroll-mt-8 flex-col gap-8">
      {data.videos.map((v) => {
        const mine = children.filter((c) => c.video_id === v.id);
        const headingId = `video-${v.id}`;
        return (
          <section key={v.id} aria-labelledby={headingId} className="flex flex-col gap-4">
            <div className="flex flex-col gap-1">
              <h2 id={headingId} className="text-section font-medium">
                {v.topic}
              </h2>
              <p className="text-caption text-text-muted">
                {v.title}
                {v.language && <> · {LANGUAGE_LABEL[v.language] ?? v.language}</>}
                {v.voice_id !== undefined && (
                  <>
                    {" · "}
                    {v.voice_id ? (
                      <Link href={`/voices/${encodeURIComponent(v.voice_id)}`} className="text-primary hover:underline">
                        voz {voiceName(v.voice_id)}
                      </Link>
                    ) : (
                      "sin locución generada"
                    )}
                  </>
                )}
              </p>
              {v.treatments && <p className="text-caption text-text-muted">{treatmentsLine(v.treatments)}</p>}
            </div>
            {brokenChildren.some((cid) => cid.includes(`--${v.id}--`)) && (
              <ErrorState
                title="No se pudo consultar algún entregable de este vídeo"
                message="Puede haber terminado o su worker no responde; reintenta en unos segundos."
                onRetry={status.retry}
              />
            )}
            {mine.length === 0 ? (
              <EmptyState message="Los entregables aparecerán cuando el plan de producción esté listo." />
            ) : (
              mine.map((c) =>
                c.deliverable ? (
                  <Card key={c.deliverable.id} className="flex flex-col gap-4">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h3 className="text-lead font-medium">{deliverableLabel(c.deliverable)}</h3>
                      <span className="text-caption text-text-muted">
                        {stageLabel(c.stage)} · {usd(c.cost_usd)}
                      </span>
                    </div>
                    {c.graph ? (
                      <details>
                        <summary className="cursor-pointer text-primary">Ver las tareas ({c.graph.tasks.length})</summary>
                        <div className="mt-4">
                          <TaskDag
                            tasks={c.graph.tasks}
                            statuses={c.tasks}
                            label={`Tareas de ${platformLabel(c.deliverable.platform)}`}
                          />
                        </div>
                      </details>
                    ) : (
                      <p className="text-caption text-text-muted">Las tareas aparecen cuando el plan de producción esté listo.</p>
                    )}
                    {c.qa && (
                      <div className="flex flex-col gap-1">
                        <p className="font-medium">
                          {c.qa.passed ? "Control de calidad superado" : "Control de calidad no superado"}
                        </p>
                        {c.qa.blocking_issues.length > 0 && (
                          <ul className="list-disc pl-6 text-text-muted">
                            {c.qa.blocking_issues.map((b, i) => (
                              <li key={i}>{b}</li>
                            ))}
                          </ul>
                        )}
                        <StyleMatch qa={c.qa} />
                      </div>
                    )}
                    <DeliverableResult result={resultOf(c.deliverable.id)} />
                  </Card>
                ) : null,
              )
            )}
          </section>
        );
      })}
      </div>

      <details className="rounded-lg border border-border bg-surface p-4">
        <summary className="cursor-pointer font-medium">Detalles técnicos</summary>
        <dl className="mt-4 grid gap-3 sm:grid-cols-2">
          <div>
            <dt className="text-caption text-text-muted">Coste</dt>
            <dd className="font-mono">
              {usd(data.cost_usd)}
              {data.budget_usd ? ` de ${usd(data.budget_usd)}` : ""}
            </dd>
          </div>
          <div>
            <dt className="text-caption text-text-muted">Campaña</dt>
            <dd className="font-mono">{id}</dd>
          </div>
        </dl>
        <ul className="mt-4 flex flex-wrap gap-4">
          {TOOL_LINKS.filter((l) => data.links[l.key]).map((l) => (
            <li key={l.key}>
              <a href={data.links[l.key]} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                {l.label}
                <span className="sr-only"> (se abre en otra pestaña)</span>
              </a>
            </li>
          ))}
          {kitsuProject && (
            <li>
              <a href={kitsuProject} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                Proyecto en Kitsu
                <span className="sr-only"> (se abre en otra pestaña)</span>
              </a>
            </li>
          )}
        </ul>
      </details>
    </AppShell>
  );
}
