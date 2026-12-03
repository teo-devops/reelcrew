"use client";
import { Archive, ArchiveRestore, ImagePlay, Layers, Smartphone } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { JobChip } from "@/components/studio/job-chip";
import { Tag } from "@/components/studio/layer-badge";
import { MediaCompare, type CompareItem } from "@/components/studio/media-compare";
import { MediaPreview } from "@/components/studio/media-preview";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";
import { ago, capabilityLabel, execLabel, execTone } from "@/lib/format";
import type { AssetRef, PlaygroundRun, PlaygroundRunRequest, PlaygroundSession } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";
import { MockupPanel } from "./mockup-panel";
import { PromoteDialog } from "./promote-dialog";
import { RunForm } from "./run-form";

const POLL_MS = 5_000;
const VISUAL = new Set(["image", "video"]);

function isRunning(s: PlaygroundSession) {
  return (
    s.runs.some((r) => r.job_views.some((j) => j.status === "RUNNING")) || s.mockups.some((m) => m.job_view?.status === "RUNNING")
  );
}

function RunCard({
  sid,
  run,
  onBase,
  onOverlay,
  onInput,
}: {
  sid: string;
  run: PlaygroundRun;
  onInput: (a: AssetRef) => void;
  onBase: (a: AssetRef) => void;
  onOverlay: (a: AssetRef) => void;
}) {
  const outputs = run.job_views.flatMap((j) => (j.status === "COMPLETED" ? (j.result?.outputs ?? []) : []));
  const templates = useApi(api.templates, [], { key: "templates", refetchOnFocus: false });
  const templateLabel = run.template ? templates.data?.generation[run.template]?.label : undefined;
  const items: CompareItem[] = run.job_views.map((j, i) => ({
    id: j.job,
    title: <span className="font-mono">seed {run.seeds[i] ?? "—"}</span>,
    body: (
      <div className="flex flex-col gap-3">
        {j.status !== "COMPLETED" ? (
          <>
            <JobChip jobId={j.job} />
            {j.error && <p className="text-caption text-danger">{j.error}</p>}
          </>
        ) : !j.result?.outputs.length ? (
          <p className="text-caption text-text-muted">El job terminó sin salidas.</p>
        ) : (
          j.result.outputs.map((o) => (
            <div key={o.path} className="flex flex-col gap-2">
              <MediaPreview asset={o} />
              {VISUAL.has(o.kind) && (
                <div className="flex flex-wrap gap-2">
                  <Button variant="ghost" size="sm" onClick={() => onBase(o)}>
                    <Smartphone className="size-4" aria-hidden />
                    Base
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => onOverlay(o)}>
                    <Layers className="size-4" aria-hidden />
                    Overlay
                  </Button>
                  {o.kind === "image" && (
                    <Button variant="ghost" size="sm" onClick={() => onInput(o)}>
                      <ImagePlay className="size-4" aria-hidden />
                      Usar como entrada
                    </Button>
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    ),
  }));
  const summary = run.kind === "voice" ? String(run.params.text ?? "") : String(run.params.prompt ?? "");
  const running = run.job_views.filter((j) => j.status === "RUNNING").length;

  return (
    <Card className="flex flex-col gap-4 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <h3 className="text-lead font-medium">
            {capabilityLabel(run.capability)}
            {run.template &&
              (templateLabel && templateLabel !== run.template ? (
                <span className="text-text-muted"> · {templateLabel}</span>
              ) : (
                <span className="font-mono text-text-muted"> · {run.template}</span>
              ))}
            {run.kind === "voice" && <span className="font-mono text-text-muted"> · {String(run.params.voice_id)}</span>}
          </h3>
          <p className="font-mono text-caption text-text-muted">
            {templateLabel && templateLabel !== run.template && `${run.template} · `}
            {run.run_id} · {run.by} · {ago(run.created)}
          </p>
          {summary && <p className="max-w-prose text-text-muted">«{summary}»</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {running > 0 ? (
            <StatusBadge status={execTone("RUNNING")}>{execLabel("RUNNING")}</StatusBadge>
          ) : (
            <PromoteDialog sid={sid} run={run} outputs={outputs} />
          )}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {run.provider && <Tag>{run.provider}</Tag>}
        {run.brand && <Tag mono>{run.brand}</Tag>}
        {run.note && <Tag>{run.note}</Tag>}
        {run.promoted.map((p) => (
          <Tag key={`${p.campaign_id}-${p.at}`}>
            Promovido a {p.campaign_id} / {p.video_id}
          </Tag>
        ))}
      </div>
      <MediaCompare items={items} columns={items.length >= 4 ? 4 : items.length === 3 ? 3 : 2} />
    </Card>
  );
}

export default function PlaygroundSessionPage({ params }: { params: Promise<{ sid: string }> }) {
  const { sid } = use(params);
  const [polling, setPolling] = useState(false);
  const { data, error, loading, retry } = useApi(
    async () => {
      const s = await api.playgroundSession(sid);
      setPolling(isRunning(s));
      return s;
    },
    [sid],
    { key: `playground:${sid}`, pollMs: polling ? POLL_MS : undefined },
  );
  const [base, setBase] = useState<AssetRef>();
  const [overlay, setOverlay] = useState<AssetRef>();
  const [input, setInput] = useState<AssetRef>();
  const chooseInput = (a: AssetRef) => {
    setInput({ ...a }); // objeto nuevo en cada clic: volver a pulsar vuelve a aplicarla
    document.getElementById("new-run-title")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const [archiveFailure, setArchiveFailure] = useState<string>();
  const [archiving, setArchiving] = useState(false);

  const launch = async (body: PlaygroundRunRequest) => {
    await api.startPlaygroundRun(sid, body);
    invalidate(`playground:${sid}`);
    invalidate("playground:sessions");
    retry();
  };

  const toggleArchive = async () => {
    if (!data) return;
    setArchiveFailure(undefined);
    setArchiving(true);
    try {
      await api.patchPlaygroundSession(sid, { archived: !data.archived });
      invalidate("playground:sessions");
      invalidate(`playground:${sid}`);
      retry();
    } catch (e) {
      setArchiveFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setArchiving(false);
    }
  };

  return (
    <AppShell
      aside={
        data ? (
          <MockupPanel
            session={data}
            base={base}
            overlay={overlay}
            onClearBase={() => setBase(undefined)}
            onClearOverlay={() => setOverlay(undefined)}
          />
        ) : undefined
      }
    >
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/playground" className="hover:text-text">
          Playground
        </Link>{" "}
        / <span className="font-mono">{sid}</span>
      </nav>
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error && !data ? (
        error instanceof ApiError && error.status === 404 ? (
          <ErrorState title="Sesión no encontrada" message={`No hay ninguna sesión ${sid} en tu playground.`} />
        ) : (
          <ErrorState title="No se pudo cargar la sesión" message={error.message} onRetry={retry} />
        )
      ) : data ? (
        <>
          <PageHeader
            eyebrow="Estudio"
            title={data.title}
            description={<span className="font-mono">rama {data.branch}</span>}
            actions={
              <Button variant="secondary" onClick={() => void toggleArchive()} disabled={archiving}>
                {data.archived ? <ArchiveRestore className="size-4" aria-hidden /> : <Archive className="size-4" aria-hidden />}
                {archiving ? "Guardando…" : data.archived ? "Desarchivar" : "Archivar"}
              </Button>
            }
          />
          {error && (
            <ErrorState
              title="No se pudo actualizar la sesión"
              message={`Se muestran los últimos datos recibidos. ${error.message}`}
              onRetry={retry}
            />
          )}
          {archiveFailure && <ErrorState title="No se pudo cambiar la sesión" message={archiveFailure} />}
          <Section
            id="new-run"
            title="Nuevo run"
            description="Una variante por semilla, cada una es un job normal (se ve en Trabajos). Solo con plantillas aprobadas. «Usar como entrada» en una imagen la lleva a una plantilla de vídeo."
          >
            <Card className="flex flex-col gap-6">
              <RunForm onLaunch={launch} input={input} />
            </Card>
          </Section>
          <Section id="runs" title="Runs" description="Los más recientes primero. Elige una salida como base u overlay para verla en el mockup.">
            {!data.runs.length ? (
              <EmptyState message="Aún no hay runs en esta sesión." />
            ) : (
              <ul className="flex flex-col gap-6">
                {[...data.runs].reverse().map((r) => (
                  <li key={r.run_id}>
                    <RunCard sid={sid} run={r} onBase={setBase} onOverlay={setOverlay} onInput={chooseInput} />
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </>
      ) : null}
    </AppShell>
  );
}
