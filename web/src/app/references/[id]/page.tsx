"use client";
import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { MediaPreview } from "@/components/studio/media-preview";
import { PageHeader, Section } from "@/components/studio/page-header";
import { Stat, StatRow } from "@/components/studio/stat";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, ApiError } from "@/lib/api";
import type { ReferenceDetail } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";

const POLL_MS = 5_000;
const STAGE: Record<string, string> = {
  measuring: "Midiendo el vídeo (planos, voz, texto en pantalla, zooms, color y audio)…",
  reading: "Leyendo la línea de diseño en las hojas de fotogramas…",
};

const isRunning = (r: ReferenceDetail) => r.status?.stage === "measuring" || r.status?.stage === "reading";

type Measured = Record<string, Record<string, unknown>>;
const get = (m: Measured, path: string): unknown =>
  path.split(".").reduce<unknown>((o, k) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined), m);
const n = (v: unknown, digits = 1) => (typeof v === "number" ? Number(v.toFixed(digits)).toString() : "—");
const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 100)} %` : "—");

function Measures({ m }: { m: Measured }) {
  const shares = (get(m, "transitions.share") ?? {}) as Record<string, number>;
  const rows: [string, string][] = [
    ["Duración", `${n(get(m, "format.duration"))} s · ${get(m, "format.width") ?? "?"}×${get(m, "format.height") ?? "?"}`],
    ["Cortes en los 3 primeros s", n(get(m, "rhythm.hook_cuts"), 0)],
    ["Primera palabra", `${n(get(m, "speech.first_word_s"), 2)} s`],
    ["Banda del subtítulo", get(m, "text.subtitles.count") ? `${pct(get(m, "text.subtitles.band_y"))} del alto` : "sin subtítulos"],
    ["Palabras por golpe", n(get(m, "text.subtitles.words_per_hit"))],
    ["Subtítulos en mayúsculas", pct(get(m, "text.subtitles.uppercase"))],
    ["Rótulos", n(get(m, "text.titles.count"), 0)],
    ["Transiciones", Object.entries(shares).map(([k, v]) => `${k} ${Math.round(v * 100)} %`).join(" · ") || "—"],
    ["Música bajo la voz", get(m, "audio.music_bed") ? `sí, ${n(get(m, "audio.bed_under_voice_db"))} dB` : "no"],
  ];
  return (
    <div className="flex flex-col gap-4">
      <StatRow>
        <Stat label="Plano medio" value={`${n(get(m, "rhythm.asl_s"))} s`} note={`${n(get(m, "rhythm.shots"), 0)} planos`} />
        <Stat label="Cortes por minuto" value={n(get(m, "rhythm.cuts_per_min"))} />
        <Stat label="Palabras por minuto" value={n(get(m, "speech.wpm"), 0)} />
        <Stat label="Punch-ins por minuto" value={n(get(m, "motion.punch_ins_per_min"))} />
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

function Style({ data }: { data: ReferenceDetail }) {
  const s = data.style!;
  const p = s.interpreted;
  const palette = ((get(s.measured, "color.palette") ?? []) as { hex: string; share: number }[]).slice(0, 8);
  return (
    <>
      <Section id="measured" title="Medido" description="Lo calcula el código sobre el vídeo; la lectura de diseño no puede contradecirlo.">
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

      <Section id="graphic" title="Línea gráfica" description={`${p.tone} · energía ${p.energy} · fuente ${p.font_class}`}>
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
                  <TableCell className="font-mono">{e.kind}</TableCell>
                  <TableCell>{e.description}</TableCell>
                  <TableCell>{e.position}</TableCell>
                  <TableCell>{e.frequency}</TableCell>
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
              <dd>{p.caption_animation}</dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Fondo</dt>
              <dd>{p.caption_background}</dd>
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

      <Section id="structure" title="Hook y estructura" description={p.hook_pattern || undefined}>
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

export default function ReferencePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [busy, setBusy] = useState(false);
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

  const reanalyze = async () => {
    setBusy(true);
    setFailure(undefined);
    try {
      await api.reanalyzeReference(id);
      invalidate(key);
      retry();
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const stage = data?.status?.stage;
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
            title={id}
            description={data.summary || <span className="font-mono">{data.video}</span>}
            actions={
              <>
                {stage === "failed" ? (
                  <StatusBadge status="failed">Análisis fallido</StatusBadge>
                ) : running ? (
                  <StatusBadge status="running">Analizando</StatusBadge>
                ) : data.analyzed ? (
                  <StatusBadge status="done">Analizada</StatusBadge>
                ) : (
                  <StatusBadge status="pending">Sin analizar</StatusBadge>
                )}
                <Button variant="secondary" onClick={reanalyze} disabled={busy || running}>
                  <RefreshCw aria-hidden className="size-4" />
                  {busy ? "Lanzando…" : "Reanalizar"}
                </Button>
              </>
            }
          />
          {failure && <ErrorState title="No se pudo lanzar el análisis" message={failure} />}
          {running && stage && (
            <p role="status" className="rounded-md bg-status-running-bg p-3 text-caption text-status-running-fg">
              {STAGE[stage]} Tarda unos minutos; esta página se actualiza sola.
            </p>
          )}
          {stage === "failed" && data.status?.error && (
            <ErrorState title="El análisis falló" message={data.status.error} />
          )}
          {data.style ? (
            <Style data={data} />
          ) : (
            !running && <EmptyState message="Esta referencia aún no tiene ficha de estilo. Usa «Reanalizar»." />
          )}
          {data.sheets.length > 0 && (
            <Section id="sheets" title="Hojas de fotogramas" description="Los fotogramas que se leyeron: el hook denso, uno por plano y uno por rótulo, con su tiempo.">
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
