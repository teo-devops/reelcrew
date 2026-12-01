"use client";
import { Clapperboard } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { MediaPreview } from "@/components/studio/media-preview";
import { PageHeader, Section } from "@/components/studio/page-header";
import { Stat, StatRow } from "@/components/studio/stat";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, ApiError } from "@/lib/api";
import type { ReferenceDetail } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { ReferenceBadge } from "../reference-badge";
import { EditReferenceDialog, ReanalyzeDialog, RestoreDialog } from "./edit-dialog";
import { get, plainSummary, say } from "./summary";

const POLL_MS = 5_000;
const STAGE: Record<string, string> = {
  measuring: "Midiendo el vídeo (planos, voz, texto en pantalla, zooms, color y audio)…",
  reading: "Describiendo la línea gráfica a partir de los fotogramas…",
};

const isRunning = (r: ReferenceDetail) => r.status?.stage === "measuring" || r.status?.stage === "reading";

type Measured = Record<string, Record<string, unknown>>;
const n = (v: unknown, digits = 1) => (typeof v === "number" ? Number(v.toFixed(digits)).toString() : "—");
const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 100)} %` : "—");

function Measures({ m }: { m: Measured }) {
  const shares = (get(m, "transitions.share") ?? {}) as Record<string, number>;
  const rows: [string, string][] = [
    ["Duración", `${n(get(m, "format.duration"))} s · ${get(m, "format.width") ?? "?"}×${get(m, "format.height") ?? "?"}`],
    ["Cortes en los 3 primeros s", n(get(m, "rhythm.hook_cuts"), 0)],
    ["Primera palabra", typeof get(m, "speech.first_word_s") === "number" ? `${n(get(m, "speech.first_word_s"), 2)} s` : "sin voz"],
    ["Altura del subtítulo", get(m, "text.subtitles.count") ? `al ${pct(get(m, "text.subtitles.band_y"))} desde arriba` : "sin subtítulos"],
    ["Palabras en cada subtítulo", n(get(m, "text.subtitles.words_per_hit"))],
    ["Subtítulos en mayúsculas", pct(get(m, "text.subtitles.uppercase"))],
    ["Rótulos (texto que no se dice)", n(get(m, "text.titles.count"), 0)],
    ["Transiciones", Object.entries(shares).map(([k, v]) => `${say(k)} ${Math.round(v * 100)} %`).join(" · ") || "—"],
    ["Música bajo la voz", get(m, "audio.music_bed") ? `sí, ${n(get(m, "audio.bed_under_voice_db"))} dB` : "no"],
  ];
  return (
    <div className="flex flex-col gap-4">
      <StatRow>
        <Stat label="Plano medio" value={`${n(get(m, "rhythm.asl_s"))} s`} note="Cuánto dura de media cada plano entre dos cortes" />
        <Stat label="Cortes por minuto" value={n(get(m, "rhythm.cuts_per_min"))} note={`${n(get(m, "rhythm.shots"), 0)} planos en total`} />
        <Stat
          label="Palabras por minuto"
          value={get(m, "speech.wpm") ? n(get(m, "speech.wpm"), 0) : "Sin voz"}
          note="Velocidad del habla; 150 es una conversación normal"
        />
        <Stat label="Zooms de golpe por minuto" value={n(get(m, "motion.punch_ins_per_min"))} note="Acercar la imagen de repente sobre el mismo plano, para enfatizar" />
      </StatRow>
      <Card className="p-4">
        <dl className="grid grid-cols-2 gap-3 md:grid-cols-3">
          {rows.map(([k, v]) => (
            <div key={k}>
              <dt className="text-caption text-text-muted">{k}</dt>
              <dd className="tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

function Style({ data, action }: { data: ReferenceDetail; action?: React.ReactNode }) {
  const s = data.style!;
  const p = s.interpreted;
  const summary = plainSummary(s.measured);
  const palette = ((get(s.measured, "color.palette") ?? []) as { hex: string; share: number }[]).slice(0, 8);
  return (
    <>
      <Section id="plain" title="En pocas palabras">
        <Card className="p-4">
          <ul className="flex list-disc flex-col gap-1 pl-5">
            {summary.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </Card>
      </Section>

      <Section id="measured" title="Medido" action={action} description="Cifras sacadas del propio vídeo, no estimadas: son las que se usan para aplicar el estilo y para el control de calidad.">
        <Measures m={s.measured} />
      </Section>

      {palette.length > 0 && (
        <Section id="palette" title="Paleta">
          <Card>
            {/* Las muestras son el dato (colores medidos del vídeo), no estilo de la web */}
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {palette.map((c) => (
                <li key={c.hex} className="flex flex-col gap-2">
                  <span aria-hidden className="h-14 rounded-md border border-border" style={{ background: c.hex }} />
                  <span className="flex flex-col">
                    <span className="font-mono text-caption">{c.hex}</span>
                    <span className="text-caption text-text-muted">{Math.round(c.share * 100)} % de la imagen</span>
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </Section>
      )}

      {p ? <Interpreted p={p} /> : (
        <Section id="graphic" title="Línea gráfica">
          <p className="rounded-md bg-status-awaiting-bg p-3 text-caption text-status-awaiting-fg">
            La descripción de la línea gráfica (elementos, subtítulos, arranque, qué copiar) aún no está: la escribe la IA
            y no ha podido terminar. Las cifras medidas ya sirven para aplicar el estilo a una campaña y para el control
            de calidad. Usa «Volver a analizar» cuando la IA esté disponible.
          </p>
        </Section>
      )}
    </>
  );
}

function Interpreted({ p }: { p: NonNullable<NonNullable<ReferenceDetail["style"]>["interpreted"]> }) {
  return (
    <>
      <Section id="graphic" title="Línea gráfica" description={`Tono ${p.tone} · energía ${say(p.energy)} · letra ${say(p.font_class)}`}>
        {p.graphic_elements.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Elemento</TableHead>
                <TableHead>Cómo es</TableHead>
                <TableHead>Dónde</TableHead>
                <TableHead>Frecuencia</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {p.graphic_elements.map((e, i) => (
                <TableRow key={i}>
                  <TableCell>{say(e.kind)}</TableCell>
                  <TableCell>{e.description}</TableCell>
                  <TableCell>{say(e.position)}</TableCell>
                  <TableCell>{say(e.frequency)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <EmptyState message="No se leyeron elementos gráficos." />
        )}
        {p.visual_references.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {p.visual_references.map((r) => (
              <Tag key={r}>{r}</Tag>
            ))}
          </div>
        )}
      </Section>

      <Section id="captions" title="Subtítulos y transiciones">
        <Card className="p-4">
          <dl className="grid grid-cols-2 gap-3 md:grid-cols-3">
            <div>
              <dt className="text-caption text-text-muted">Animación</dt>
              <dd>{say(p.caption_animation)}</dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Fondo</dt>
              <dd>{say(p.caption_background)}</dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Resaltado</dt>
              <dd>{p.caption_highlight || "—"}</dd>
            </div>
            <div className="col-span-2 md:col-span-3">
              <dt className="text-caption text-text-muted">Transiciones</dt>
              <dd>{p.transitions_notes || "—"}</dd>
            </div>
          </dl>
        </Card>
      </Section>

      <Section id="structure" title="Arranque y estructura" description={p.hook_pattern ? `Arranque: ${p.hook_pattern}` : undefined}>
        {p.structure.length ? (
          <ol className="flex list-decimal flex-col gap-1 pl-5">
            {p.structure.map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ol>
        ) : (
          <EmptyState message="Sin estructura leída." />
        )}
      </Section>

      <Section id="moves" title="Qué copiar y qué no">
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="p-4">
            <h3 className="mb-2 text-body font-medium">Qué copiar</h3>
            <ul className="flex list-disc flex-col gap-1 pl-5">
              {p.moves_to_steal.map((x, i) => (
                <li key={i}>{x}</li>
              ))}
            </ul>
          </Card>
          <Card className="p-4">
            <h3 className="mb-2 text-body font-medium">Qué no</h3>
            <ul className="flex list-disc flex-col gap-1 pl-5">
              {p.avoid.map((x, i) => (
                <li key={i}>{x}</li>
              ))}
            </ul>
          </Card>
        </div>
      </Section>
    </>
  );
}

const STEPS = ["Subida", "Medir", "Describir", "Lista"] as const;

/** Pasos del análisis (mismo dibujo que el riel de etapas de una campaña): hechos, el actual y los que faltan. */
function AnalysisSteps({ measured, analyzed, stage }: { measured: boolean; analyzed: boolean; stage?: string }) {
  const at = analyzed ? 4 : stage === "measuring" || (!measured && stage !== "reading") ? 1 : 2;
  const broken = stage === "failed";
  // Un paso solo está «en curso» si hay trabajo de verdad (o acaba de fallar); si no, queda pendiente
  const active = stage === "measuring" || stage === "reading" || broken;
  const now = STEPS[Math.min(at, 3)];
  return (
    <div className="flex flex-col gap-2">
      <ol aria-label={`Análisis: ${active ? now : analyzed ? "listo" : "pendiente"}`} className="flex w-full items-center gap-1">
        {STEPS.map((st, i) => {
          const state = i < at ? "done" : i === at && active ? "current" : "todo";
          return (
            <li key={st} aria-current={state === "current" ? "step" : undefined} className="flex min-w-0 flex-1 flex-col gap-1">
              <span
                className={cn(
                  "h-1 rounded-sm",
                  state === "done" && "bg-primary",
                  state === "current" && (broken ? "bg-danger" : "bg-status-awaiting-fg"),
                  state === "todo" && "bg-border",
                )}
              />
              <span className={cn("truncate text-caption", state === "current" ? "font-medium text-text" : "text-text-muted")}>
                {st}
              </span>
              <span className="sr-only">{state === "done" ? "hecho" : state === "current" ? (broken ? "falló" : "en curso") : "pendiente"}</span>
            </li>
          );
        })}
      </ol>
      {stage && STAGE[stage] && (
        <p role="status" className="text-caption text-text-muted">
          {STAGE[stage]} Suele tardar unos minutos; esta página se actualiza sola.
        </p>
      )}
    </div>
  );
}

export default function ReferencePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [failure, setFailure] = useState<string>();
  const key = `references:${id}`;
  // Se refresca solo mientras el análisis está en marcha
  const [polling, setPolling] = useState(false);
  const { data, error, loading, retry } = useApi(
    async () => {
      const r = await api.reference(id);
      setPolling(isRunning(r));
      return r;
    },
    [id],
    { key, pollMs: polling ? POLL_MS : undefined },
  );
  const running = data ? isRunning(data) : false;

  const refresh = () => {
    invalidate(key);
    invalidate("references");
    retry();
  };

  const stage = data?.status?.stage;
  // «Volver a analizar» vive junto a los pasos cuando se ven; si no, junto a lo medido (nunca en los dos)
  const showSteps = Boolean(data && (running || stage === "failed" || !data.analyzed));
  return (
    <AppShell>
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/references" className="hover:text-text">
          Referencias
        </Link>{" "}
        / <span className="font-mono">{id}</span>
      </nav>
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error && !data ? (
        error instanceof ApiError && error.status === 404 ? (
          <ErrorState title="Referencia no encontrada" message={`No hay ninguna referencia con id ${id} en la biblioteca.`} />
        ) : (
          <ErrorState title="No se pudo cargar la referencia" message={error.message} onRetry={retry} />
        )
      ) : data ? (
        <>
          <PageHeader
            eyebrow="Biblioteca"
            title={data.name}
            description={data.summary || data.note || undefined}
            actions={
              <>
                <ReferenceBadge card={data} />
                {data.archived ? (
                  <>
                    <EditReferenceDialog card={data} onSaved={refresh} />
                    <RestoreDialog refId={id} onRestored={refresh} />
                  </>
                ) : (
                  <>
                    <EditReferenceDialog card={data} onSaved={refresh} />
                    {data.measured && (
                      <Button asChild>
                        <Link href={`/campaigns/new?style=${encodeURIComponent(id)}`}>
                          <Clapperboard aria-hidden className="size-4" />
                          Usar en una campaña nueva
                        </Link>
                      </Button>
                    )}
                  </>
                )}
              </>
            }
          />
          {failure && <ErrorState title="No se pudo completar la acción" message={failure} />}
          {showSteps && (
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0 sm:flex-1">
                <AnalysisSteps measured={data.measured} analyzed={data.analyzed} stage={stage} />
              </div>
              {!running && !data.archived && <ReanalyzeDialog refId={id} onStarted={refresh} />}
            </div>
          )}
          {stage === "failed" && data.status?.error && (
            <ErrorState
              title={data.measured ? "No se pudo describir la línea gráfica" : "No se pudo medir el vídeo"}
              message={
                data.measured
                  ? `La IA no respondió, así que falta la descripción. Las cifras medidas sí están y ya se pueden usar. Detalle técnico: ${data.status.error}`
                  : `Comprueba que el vídeo se reproduce y vuelve a analizarlo. Detalle técnico: ${data.status.error}`
              }
            />
          )}
          {data.video_asset.url && (
            <Section
              id="video"
              title="Vídeo de referencia"
            >
              <div className="max-w-sm">
                <MediaPreview asset={data.video_asset} showPath={false} />
              </div>
            </Section>
          )}
          {data.style ? (
            <Style
              data={data}
              action={!showSteps && !data.archived ? <ReanalyzeDialog refId={id} onStarted={refresh} /> : undefined}
            />
          ) : (
            !running && <EmptyState message="Esta referencia aún no se ha medido. Usa «Volver a analizar»." />
          )}
          {data.sheets.length > 0 && (
            <Section id="sheets" title="Fotogramas estudiados" description="Los fotogramas en los que se basó la descripción, con su tiempo: el arranque con detalle, uno por plano y uno por cada rótulo.">
              <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {data.sheets.map((s) => (
                  <li key={s.path}>
                    <MediaPreview asset={s} showPath={false} />
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </>
      ) : null}
    </AppShell>
  );
}
