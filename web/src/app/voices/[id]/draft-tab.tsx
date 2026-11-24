"use client";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Section } from "@/components/studio/page-header";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Slider } from "@/components/ui/slider";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { VoiceDetail, VoiceFunction, VoiceParam, VoicePreset } from "@/lib/types";
import { VOICE_FUNCTIONS } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";

const PARAMS: { key: VoiceParam; label: string; min: number; max: number }[] = [
  { key: "exaggeration", label: "Expresividad", min: 0, max: 2 },
  { key: "cfg_weight", label: "Ritmo", min: 0, max: 1 },
  { key: "temperature", label: "Variación", min: 0.05, max: 2 },
];
const FUNCTION_LABEL: Record<VoiceFunction, string> = { hook: "Hook", desarrollo: "Desarrollo", cierre: "Cierre" };

type Row = { term: string; spoken: string };
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function DraftTab({ voice }: { voice: VoiceDetail }) {
  const latest = voice.versions[0];
  const who = useWho();
  const draft = useApi(() => api.voiceDraft(voice.id), [voice.id], { key: `voices:${voice.id}:draft`, refetchOnFocus: false });
  const [rows, setRows] = useState<Row[]>([]);
  const [presets, setPresets] = useState<Record<VoiceFunction, VoicePreset>>(latest.presets);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState<null | "save" | "publish">(null);
  const [failure, setFailure] = useState<string>();
  const [done, setDone] = useState<string>();

  useEffect(() => {
    if (!draft.data) return;
    setRows(Object.entries(draft.data.lexicon).map(([term, spoken]) => ({ term, spoken })));
    setPresets(
      Object.fromEntries(VOICE_FUNCTIONS.map((f) => [f, { ...latest.presets[f], ...draft.data?.presets[f] }])) as Record<
        VoiceFunction,
        VoicePreset
      >,
    );
    setNotes(draft.data.notes);
  }, [draft.data, latest.presets]);

  if (draft.loading && !draft.data) return <LoadingState rows={3} />;
  if (draft.error && !draft.data)
    return <ErrorState title="No se pudo cargar el borrador" message={draft.error.message} onRetry={draft.retry} />;

  const lexicon = Object.fromEntries(rows.filter((r) => r.term.trim() && r.spoken.trim()).map((r) => [r.term.trim(), r.spoken.trim()]));
  // Solo se guardan los presets que difieren del valor por defecto de la plataforma
  const customPresets = Object.fromEntries(
    VOICE_FUNCTIONS.filter((f) => !same(presets[f], latest.presets[f]) || latest.custom_presets[f]).map((f) => [f, presets[f]]),
  );
  const changes = [
    !same(lexicon, latest.lexicon) && `léxico (${Object.keys(lexicon).length} términos)`,
    !same(customPresets, latest.custom_presets) && `presets (${Object.keys(customPresets).join(", ") || "ninguno propio"})`,
    notes !== latest.notes && "notas",
  ].filter(Boolean) as string[];
  const duplicate = rows.some((r, i) => r.term.trim() && rows.findIndex((x) => x.term.trim() === r.term.trim()) !== i);

  const run = async (kind: "save" | "publish") => {
    if (!who.commit()) return setFailure("Indica tu nombre: queda en el historial");
    setBusy(kind);
    setFailure(undefined);
    setDone(undefined);
    try {
      if (kind === "save") {
        await api.saveVoiceDraft(voice.id, { lexicon, presets: customPresets, notes });
        setDone("Borrador guardado en tu playground.");
      } else {
        const r = await api.publishVoiceVersion(voice.id, { lexicon, presets: customPresets, notes });
        invalidate("voices");
        setDone(`Publicada v${r.version}: las locuciones nuevas la usarán.`);
      }
      invalidate(`voices:${voice.id}:draft`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <Section
        id="lexicon"
        title="Léxico de pronunciación"
        description="Cómo debe sonar cada término (marcas, siglas, nombres). Se aplica al texto antes de generar; el QA acepta ambas formas."
        action={
          <Button variant="secondary" size="sm" onClick={() => setRows((r) => [...r, { term: "", spoken: "" }])}>
            <Plus className="size-4" aria-hidden />
            Añadir término
          </Button>
        }
      >
        {rows.length === 0 ? (
          <Card className="p-4 text-text-muted">Sin términos. Añade los que la voz pronuncie mal en el laboratorio.</Card>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Término</TableHead>
                <TableHead>Se pronuncia</TableHead>
                <TableHead>
                  <span className="sr-only">Acciones</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r, i) => (
                <TableRow key={i}>
                  <TableCell>
                    <Input
                      aria-label={`Término ${i + 1}`}
                      value={r.term}
                      onChange={(e) => setRows((rs) => rs.map((x, j) => (j === i ? { ...x, term: e.target.value } : x)))}
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      aria-label={`Pronunciación de ${r.term || `término ${i + 1}`}`}
                      value={r.spoken}
                      onChange={(e) => setRows((rs) => rs.map((x, j) => (j === i ? { ...x, spoken: e.target.value } : x)))}
                    />
                  </TableCell>
                  <TableCell className="w-12">
                    <Button variant="ghost" size="sm" onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>
                      <Trash2 className="size-4" aria-hidden />
                      <span className="sr-only">Quitar {r.term || `término ${i + 1}`}</span>
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {duplicate && (
          <p role="alert" className="text-caption text-danger">
            Hay términos repetidos: se queda el último.
          </p>
        )}
      </Section>

      <Section
        id="presets"
        title="Presets por función"
        description="Valores de partida de cada tipo de bloque. Prueba combinaciones en el laboratorio y guárdalas aquí desde el take que más guste."
      >
        <div className="grid gap-4 md:grid-cols-3">
          {VOICE_FUNCTIONS.map((f) => (
            <Card key={f} className="flex flex-col gap-4 p-4">
              <h3 className="text-lead font-medium">{FUNCTION_LABEL[f]}</h3>
              {PARAMS.map((p) => (
                <div key={p.key} className="flex flex-col gap-2">
                  <div className="flex items-center justify-between text-caption">
                    <span className="text-text-muted">{p.label}</span>
                    <span className="font-mono tabular-nums">{presets[f][p.key].toFixed(2)}</span>
                  </div>
                  <Slider
                    thumbLabels={[`${p.label} de ${FUNCTION_LABEL[f]}`]}
                    min={p.min}
                    max={p.max}
                    step={0.05}
                    value={[presets[f][p.key]]}
                    onValueChange={([v]) => setPresets((ps) => ({ ...ps, [f]: { ...ps[f], [p.key]: Math.round(v * 100) / 100 } }))}
                  />
                </div>
              ))}
            </Card>
          ))}
        </div>
      </Section>

      <Section id="publish" title="Guardar y publicar" description={`Base: v${latest.version}.`}>
        <Card className="flex flex-col gap-6">
          <Field label="Notas de la versión">{(a) => <Textarea {...a} value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />}</Field>
          <WhoField who={who} />
          <p className="text-text-muted" aria-live="polite">
            {changes.length ? `Cambios respecto a v${latest.version}: ${changes.join(", ")}.` : `Sin cambios respecto a v${latest.version}.`}
          </p>
          {failure && <ErrorState title="No se pudo guardar" message={failure} />}
          {done && (
            <p role="status" className="text-caption text-status-done-fg">
              {done}
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            <Button variant="secondary" onClick={() => void run("save")} disabled={busy !== null}>
              {busy === "save" ? "Guardando…" : "Guardar borrador"}
            </Button>
            <Button onClick={() => void run("publish")} disabled={busy !== null || changes.length === 0}>
              {busy === "publish" ? "Publicando…" : `Publicar v${latest.version + 1}`}
            </Button>
          </div>
        </Card>
      </Section>
    </>
  );
}
