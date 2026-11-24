"use client";
import { FlaskConical, Star } from "lucide-react";
import { useMemo, useState } from "react";
import { AudioPlayer } from "@/components/studio/audio-player";
import { MediaCompare, type CompareItem } from "@/components/studio/media-compare";
import { Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { execLabel } from "@/lib/format";
import type { Take, VoiceDetail, VoiceFunction, VoiceParam } from "@/lib/types";
import { VOICE_FUNCTIONS } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";

const MAX_TAKES = 12;
const PARAMS: { key: VoiceParam; label: string; hint: string; min: number; max: number }[] = [
  { key: "exaggeration", label: "Expresividad (exaggeration)", hint: "0-2. Con los pesos v3 cambia poco.", min: 0, max: 2 },
  { key: "cfg_weight", label: "Ritmo (cfg_weight)", hint: "0-1. Más bajo = más pausado y expresivo.", min: 0, max: 1 },
  { key: "temperature", label: "Variación (temperature)", hint: "0.05-2. Más alto = más variado e inestable.", min: 0.05, max: 2 },
];
const FUNCTION_LABEL: Record<VoiceFunction, string> = { hook: "Hook (gancho)", desarrollo: "Desarrollo", cierre: "Cierre / CTA" };
const TAKE_TONE = { pending: "pending", generating: "running", measuring: "running", done: "done", failed: "failed" } as const;
const TAKE_LABEL = { pending: "En cola", generating: "Generando", measuring: "Midiendo", done: "Medido", failed: "Falló" };

/** "0.4, 0.7" -> [0.4, 0.7]; null si algún valor no es número o se sale del rango. */
function parseValues(text: string, min: number, max: number): number[] | null {
  const vals = text.split(",").map((s) => s.trim()).filter(Boolean).map(Number);
  if (!vals.length || vals.some((v) => !Number.isFinite(v) || v < min || v > max)) return null;
  return [...new Set(vals)];
}

function QaBadges({ take }: { take: Take }) {
  const q = take.qa;
  if (take.status !== "done") return null;
  const items: [string, string, boolean][] = [
    ["WER", `${((q.wer ?? 0) * 100).toFixed(1)} %`, (q.wer ?? 1) <= 0.05],
    ["Silencios largos", String(q.long_gaps_s?.length ?? 0), !(q.long_gaps_s?.length ?? 0)],
    ["Loudness", q.lufs != null ? `${q.lufs.toFixed(1)} LUFS` : "—", true],
    ["Duración", q.duration_s != null ? `${q.duration_s.toFixed(1)} s${q.duration_ratio ? ` (×${q.duration_ratio})` : ""}` : "—",
      q.duration_ratio == null || Math.abs(q.duration_ratio - 1) <= 0.25],
  ];
  return (
    <dl className="grid grid-cols-2 gap-2">
      {items.map(([k, v, ok]) => (
        <div key={k}>
          <dt className="text-caption text-text-muted">{k}</dt>
          <dd className={ok ? "tabular-nums" : "tabular-nums text-danger"}>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Stars({ value, onChange, label }: { value: number; onChange: (n: number) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1">
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          role="radio"
          aria-checked={value === n}
          aria-label={`${n} de 5`}
          onClick={() => onChange(value === n ? 0 : n)}
          className="cursor-pointer rounded-sm p-1 text-text-muted hover:text-text"
        >
          <Star className={n <= value ? "size-4 fill-current text-status-awaiting-fg" : "size-4"} aria-hidden />
        </button>
      ))}
    </div>
  );
}

function BatchView({ voice, batchId }: { voice: VoiceDetail; batchId: string }) {
  const { data, error, loading, retry } = useApi(() => api.voiceBatch(voice.id, batchId), [voice.id, batchId], {
    key: `voices:${voice.id}:batch:${batchId}`,
    pollMs: 5_000,
  });
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [failure, setFailure] = useState<string>();
  const [saved, setSaved] = useState<string>();
  const [fn, setFn] = useState<VoiceFunction>("desarrollo");

  if (loading && !data) return <LoadingState rows={3} />;
  if (error && !data) return <ErrorState title="No se pudo cargar el lote" message={error.message} onRetry={retry} />;
  if (!data) return null;

  const stars = (t: Take) => ratings[t.take_id] ?? t.rating.stars ?? 0;
  const rate = async (t: Take, n: number) => {
    setRatings((r) => ({ ...r, [t.take_id]: n }));
    try {
      await api.rateTake(voice.id, batchId, t.take_id, { stars: n, favorite: n >= 4, notes: t.rating.notes ?? "" });
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    }
  };
  const saveAsPreset = async (t: Take) => {
    setFailure(undefined);
    try {
      const draft = await api.voiceDraft(voice.id);
      const base = voice.versions[0].presets[fn];
      await api.saveVoiceDraft(voice.id, {
        lexicon: draft.lexicon,
        notes: draft.notes,
        presets: { ...draft.presets, [fn]: { ...base, ...t.overrides } },
      });
      invalidate(`voices:${voice.id}:draft`);
      setSaved(`${t.take_id} guardado como preset de «${FUNCTION_LABEL[fn]}» en el borrador (pestaña Léxico y presets).`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    }
  };

  // Mejor valorados primero: el A/B compara los dos primeros
  const takes = [...data.takes].sort((a, b) => stars(b) - stars(a) || a.take_id.localeCompare(b.take_id));
  const items: CompareItem[] = takes.map((t) => ({
    id: t.take_id,
    title: (
      <span className="flex flex-wrap items-center gap-2">
        <span className="font-mono">{t.take_id}</span>
        <span className="font-mono text-caption text-text-muted">
          seed {t.seed}
          {Object.entries(t.overrides).map(([k, v]) => ` · ${k} ${v}`)}
        </span>
      </span>
    ),
    body: (
      <div className="flex flex-col gap-3">
        <StatusBadge status={TAKE_TONE[t.status]}>{TAKE_LABEL[t.status]}</StatusBadge>
        {t.audio?.url && <AudioPlayer src={t.audio.url} label={`el take ${t.take_id}`} compact />}
        {t.error && <p className="text-caption text-danger">{t.error}</p>}
        <QaBadges take={t} />
        {t.qa.heard && (
          <p className="text-caption text-text-muted">
            Se oye: <q>{t.qa.heard}</q>
          </p>
        )}
        {t.status === "done" && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Stars value={stars(t)} onChange={(n) => void rate(t, n)} label={`Valoración de ${t.take_id}`} />
            <Button variant="ghost" size="sm" onClick={() => void saveAsPreset(t)}>
              Guardar como preset
            </Button>
          </div>
        )}
      </div>
    ),
  }));

  return (
    <div className="flex flex-col gap-3">
      <p className="text-text-muted">
        «{data.text}» · v{data.version} · {data.status === "done" ? "terminado" : "en curso"}
      </p>
      {failure && <ErrorState title="No se pudo guardar" message={failure} />}
      {saved && (
        <p role="status" className="text-caption text-status-done-fg">
          {saved}
        </p>
      )}
      <MediaCompare
        items={items}
        toolbar={
          <div className="w-56">
            <Select
              aria-label="Función del preset a guardar"
              value={fn}
              onValueChange={(v) => setFn(v as VoiceFunction)}
              options={VOICE_FUNCTIONS.map((f) => ({ value: f, label: `Preset: ${FUNCTION_LABEL[f]}` }))}
            />
          </div>
        }
      />
    </div>
  );
}

export function LabTab({ voice }: { voice: VoiceDetail }) {
  const latest = voice.versions[0];
  const who = useWho();
  const [text, setText] = useState("");
  const [fn, setFn] = useState<VoiceFunction>("hook");
  const [seeds, setSeeds] = useState("4242, 7");
  const [values, setValues] = useState<Record<VoiceParam, string>>(() => ({
    exaggeration: String(latest.presets.hook.exaggeration),
    cfg_weight: String(latest.presets.hook.cfg_weight),
    temperature: String(latest.presets.hook.temperature),
  }));
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [selected, setSelected] = useState<string>();
  const batches = useApi(() => api.voiceBatches(voice.id), [voice.id], { key: `voices:${voice.id}:batches` });

  const parsed = useMemo(() => {
    const grid: Partial<Record<VoiceParam, number[] | null>> = {};
    for (const p of PARAMS) grid[p.key] = parseValues(values[p.key], p.min, p.max);
    const seedList = seeds.split(",").map((s) => Number(s.trim())).filter((n) => Number.isInteger(n) && n >= 0);
    const count = PARAMS.reduce((n, p) => n * (grid[p.key]?.length ?? 0), 1) * seedList.length;
    return { grid, seedList, count };
  }, [values, seeds]);
  const invalidParam = PARAMS.find((p) => !parsed.grid[p.key]);

  const choosePreset = (f: VoiceFunction) => {
    setFn(f);
    const p = latest.presets[f];
    setValues({ exaggeration: String(p.exaggeration), cfg_weight: String(p.cfg_weight), temperature: String(p.temperature) });
  };

  const launch = async () => {
    if (!who.commit()) return setFailure("Indica tu nombre: queda en el historial");
    setBusy(true);
    setFailure(undefined);
    try {
      const grid = Object.fromEntries(PARAMS.map((p) => [p.key, parsed.grid[p.key] ?? []]));
      const r = await api.startVoiceBatch(voice.id, { text: text.trim(), function: fn, seeds: parsed.seedList, grid });
      invalidate(`voices:${voice.id}:batches`);
      batches.retry();
      setSelected(r.batch_id);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const canLaunch =
    text.trim().length > 0 && !invalidParam && parsed.seedList.length > 0 && parsed.count > 0 && parsed.count <= MAX_TAKES;

  return (
    <>
      <Section
        id="lab-new"
        title="Nuevo lote A/B"
        description="El mismo texto con cada combinación de valores y semillas. Cada take se genera en la GPU y se mide (WER, silencios, loudness). Empieza por el bloque más difícil del guion: si ese suena bien, congela esos ajustes como preset."
      >
        <Card className="flex flex-col gap-6">
          <Field label="Texto" hint="Una frase o bloque de hasta ~30 s. Se aplican el léxico y la normalización (números, siglas).">
            {(a) => <Textarea {...a} value={text} onChange={(e) => setText(e.target.value)} rows={3} />}
          </Field>
          <div className="grid gap-6 md:grid-cols-2">
            <Field label="Función del bloque" hint="Carga los valores del preset de la voz.">
              {(a) => (
                <Select
                  {...a}
                  value={fn}
                  onValueChange={(v) => choosePreset(v as VoiceFunction)}
                  options={VOICE_FUNCTIONS.map((f) => ({ value: f, label: FUNCTION_LABEL[f] }))}
                />
              )}
            </Field>
            <Field label="Semillas" hint="Separadas por comas. Misma semilla = mismo color de voz.">
              {(a) => <Input {...a} value={seeds} onChange={(e) => setSeeds(e.target.value)} className="font-mono" />}
            </Field>
          </div>
          <fieldset className="grid gap-6 md:grid-cols-3">
            <legend className="mb-3 text-body font-medium">Valores a probar (separados por comas)</legend>
            {PARAMS.map((p) => (
              <Field key={p.key} label={p.label} hint={p.hint} error={parsed.grid[p.key] ? undefined : `Números entre ${p.min} y ${p.max}`}>
                {(a) => (
                  <Input
                    {...a}
                    value={values[p.key]}
                    onChange={(e) => setValues((v) => ({ ...v, [p.key]: e.target.value }))}
                    className="font-mono"
                  />
                )}
              </Field>
            ))}
          </fieldset>
          <WhoField who={who} />
          {failure && <ErrorState title="No se pudo lanzar el lote" message={failure} />}
          <div className="flex flex-wrap items-center gap-4">
            <Button onClick={() => void launch()} disabled={!canLaunch || busy}>
              <FlaskConical className="size-4" aria-hidden />
              {busy ? "Lanzando…" : `Lanzar ${parsed.count || ""} takes`}
            </Button>
            <p className={parsed.count > MAX_TAKES ? "text-caption text-danger" : "text-caption text-text-muted"}>
              {parsed.count > MAX_TAKES
                ? `${parsed.count} takes: el máximo es ${MAX_TAKES}. Quita valores o semillas.`
                : "Se generan en tu playground; nada llega a una campaña hasta que lo publiques."}
            </p>
          </div>
        </Card>
      </Section>

      <Section id="lab-batches" title="Lotes" description="Los más recientes primero.">
        {batches.loading && !batches.data ? (
          <LoadingState rows={2} />
        ) : batches.error ? (
          <ErrorState title="No se pudieron listar los lotes" message={batches.error.message} onRetry={batches.retry} />
        ) : !batches.data?.length ? (
          <EmptyState message="Aún no hay lotes de esta voz." />
        ) : (
          <ul className="flex flex-wrap gap-2" aria-label="Lotes de la voz">
            {batches.data.map((b) => (
              <li key={b.batch_id}>
                <Button
                  variant={(selected ?? batches.data?.[0]?.batch_id) === b.batch_id ? "primary" : "secondary"}
                  size="sm"
                  aria-pressed={(selected ?? batches.data?.[0]?.batch_id) === b.batch_id}
                  onClick={() => setSelected(b.batch_id)}
                >
                  <span className="font-mono">{b.batch_id}</span> · {b.takes} takes · {execLabel(b.status)}
                </Button>
              </li>
            ))}
          </ul>
        )}
        {(selected ?? batches.data?.[0]?.batch_id) && (
          <BatchView voice={voice} batchId={(selected ?? batches.data?.[0]?.batch_id) as string} />
        )}
      </Section>
    </>
  );
}
