"use client";
import { Sparkles, ShieldOff } from "lucide-react";
import { useState } from "react";
import { AudioPlayer, type AudioAnalysis } from "@/components/studio/audio-player";
import { JobChip } from "@/components/studio/job-chip";
import { AssetPath, MediaPreview } from "@/components/studio/media-preview";
import { Section } from "@/components/studio/page-header";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Switch } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input, Label, Textarea } from "@/components/ui/field";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { AssetRef, JobDetail, VoiceDetail } from "@/lib/types";
import { invalidate } from "@/lib/use-api";
import { SpectrogramCanvas } from "@/vendor/openreel/spectrogram-canvas";

function Measures({ a }: { a: AudioAnalysis }) {
  const rows: [string, string][] = [
    ["Duración", `${a.duration.toFixed(1)} s`],
    ["Muestreo", `${(a.sampleRate / 1000).toFixed(1)} kHz · ${a.channels === 1 ? "mono" : `${a.channels} canales`}`],
    ["Loudness", Number.isFinite(a.lufs) ? `${a.lufs.toFixed(1)} LUFS` : "—"],
    ["Pico", Number.isFinite(a.truePeak) ? `${a.truePeak.toFixed(1)} dBTP` : "—"],
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt className="text-caption text-text-muted">{k}</dt>
          <dd className="tabular-nums">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Referencia con forma de onda, medidas del navegador y espectrograma (ruido, zumbidos, sibilancia). */
function ReferenceCard({ asset, label }: { asset: AssetRef; label: string }) {
  const [a, setA] = useState<AudioAnalysis>();
  return (
    <div className="flex flex-col gap-3">
      <AssetPath asset={asset} />
      {asset.url ? (
        <>
          <AudioPlayer src={asset.url} label={label} onAnalysis={setA} />
          {a && (
            <>
              <Measures a={a} />
              <SpectrogramCanvas spectrogram={a.spectrogram} label={`Espectrograma de ${label}`} />
            </>
          )}
        </>
      ) : (
        <p className="text-caption text-text-muted">Sin acceso al lago: solo la ruta.</p>
      )}
    </div>
  );
}

function PrepareDialog({ voice }: { voice: VoiceDetail }) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [denoise, setDenoise] = useState(true);
  const [start, setStart] = useState("0");
  const [maxS, setMaxS] = useState("30");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [job, setJob] = useState<{ id: string; out: string }>();
  const [result, setResult] = useState<JobDetail>();
  const [published, setPublished] = useState<number>();

  const launch = async () => {
    if (!who.commit()) return setFailure("Indica tu nombre: queda en el historial");
    setBusy(true);
    setFailure(undefined);
    setResult(undefined);
    try {
      const r = await api.prepareReference(voice.id, {
        version: voice.latest,
        denoise,
        start_s: Number(start) || 0,
        max_s: Math.min(30, Math.max(6, Number(maxS) || 30)),
      });
      setJob({ id: r.job_id, out: r.out_path });
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const publish = async () => {
    if (!job) return;
    setBusy(true);
    setFailure(undefined);
    try {
      const r = await api.publishVoiceVersion(voice.id, { reference_path: job.out, notes: "referencia optimizada" });
      setPublished(r.version);
      invalidate(`voices`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const output = result?.result?.outputs[0];
  const detail = result?.result?.detail as { warnings?: string[] } | undefined;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary" disabled={Boolean(voice.revoked)}>
          <Sparkles className="size-4" aria-hidden />
          Optimizar referencia
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Optimizar referencia"
        description="Recorta silencios, pasa a mono 44.1 kHz, normaliza loudness y atenúa el ruido (job voice.prepare). El resultado queda en tu playground: escúchalo antes de publicarlo como versión nueva."
      >
        <div className="flex items-center gap-3">
          <Switch id="denoise" checked={denoise} onCheckedChange={setDenoise} />
          <Label htmlFor="denoise">Atenuar ruido de fondo</Label>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Empezar en (s)" hint="Salta el principio si hay ruido o titubeos.">
            {(a) => <Input {...a} type="number" min={0} step={0.5} value={start} onChange={(e) => setStart(e.target.value)} />}
          </Field>
          <Field label="Duración máxima (s)" hint="Entre 6 y 30 s.">
            {(a) => <Input {...a} type="number" min={6} max={30} step={1} value={maxS} onChange={(e) => setMaxS(e.target.value)} />}
          </Field>
        </div>
        <WhoField who={who} />
        {job && (
          <div className="flex flex-col gap-3 rounded-md border border-border p-3">
            <JobChip jobId={job.id} onDone={setResult} />
            {result?.error && <ErrorState title="La optimización falló" message={result.error} />}
            {output && <ReferenceCard asset={output} label="la referencia optimizada" />}
            {detail?.warnings?.length ? (
              <ul className="text-caption text-status-awaiting-fg">
                {detail.warnings.map((w) => (
                  <li key={w}>! {w}</li>
                ))}
              </ul>
            ) : null}
            {published && (
              <p role="status" className="text-caption text-status-done-fg">
                Publicada como v{published}.
              </p>
            )}
          </div>
        )}
        {failure && <ErrorState title="No se pudo completar" message={failure} />}
        <DialogFooter>
          <Button variant="secondary" onClick={() => setOpen(false)}>
            Cerrar
          </Button>
          {output && !published ? (
            <Button onClick={() => void publish()} disabled={busy}>
              {busy ? "Publicando…" : `Publicar como v${voice.latest + 1}`}
            </Button>
          ) : (
            <Button onClick={() => void launch()} disabled={busy || (Boolean(job) && !result)}>
              {busy ? "Lanzando…" : job ? "Repetir con estos ajustes" : "Optimizar"}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RevokeDialog({ voice }: { voice: VoiceDetail }) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<{ who?: string; reason?: string }>({});
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const revoke = async () => {
    const errs = { who: who.name.trim() ? undefined : "Indica tu nombre", reason: reason.trim() ? undefined : "Indica el motivo" };
    setErrors(errs);
    if (errs.who || errs.reason) return;
    who.commit();
    setBusy(true);
    setFailure(undefined);
    try {
      await api.revokeVoice(voice.id, reason.trim());
      invalidate("voices");
      setOpen(false);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="danger" disabled={Boolean(voice.revoked)}>
          <ShieldOff className="size-4" aria-hidden />
          Revocar voz
        </Button>
      </DialogTrigger>
      <DialogContent
        title={`Revocar ${voice.id}`}
        description="Desde ahora no se generará con ninguna versión de esta voz. No se borra nada: lo ya generado queda trazado. No se puede deshacer desde la web."
      >
        <Field label="Motivo" hint="p. ej. el dueño retira el consentimiento." error={errors.reason}>
          {(a) => <Textarea {...a} value={reason} onChange={(e) => setReason(e.target.value)} rows={3} />}
        </Field>
        <WhoField who={who} error={errors.who} />
        {failure && <ErrorState title="No se pudo revocar" message={failure} />}
        <DialogFooter>
          <Button variant="secondary" onClick={() => setOpen(false)}>
            Cancelar
          </Button>
          <Button variant="danger" onClick={() => void revoke()} disabled={busy}>
            {busy ? "Revocando…" : "Revocar"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function OverviewTab({ voice, warnOnReference }: { voice: VoiceDetail; warnOnReference?: boolean }) {
  const latest = voice.versions[0];
  return (
    <>
      <Section
        id="reference"
        title="Referencia"
        description={`La grabación que clona Chatterbox (v${latest.version}).`}
        action={<PrepareDialog voice={voice} />}
      >
        {warnOnReference && (
          <p role="status" className="rounded-md bg-status-awaiting-bg p-3 text-caption text-status-awaiting-fg">
            La referencia tiene avisos (duración, muestreo o canales). «Optimizar referencia» suele resolverlos.
          </p>
        )}
        <Card className="p-4">
          <ReferenceCard asset={latest.reference} label={`la referencia v${latest.version}`} />
        </Card>
      </Section>

      <Section id="versions" title="Versiones" description="Cada cambio de referencia, léxico o presets es una versión nueva; lo generado sigue apuntando a la suya.">
        <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Versión</TableHead>
                <TableHead>Acento · modelo</TableHead>
                <TableHead>Léxico</TableHead>
                <TableHead>Presets propios</TableHead>
                <TableHead>Notas</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {voice.versions.map((v) => (
                <TableRow key={v.version}>
                  <TableCell className="font-mono">v{v.version}</TableCell>
                  <TableCell>
                    {v.accent} <span className="font-mono text-caption text-text-muted">{v.model}</span>
                  </TableCell>
                  <TableCell className="tabular-nums">{Object.keys(v.lexicon).length} términos</TableCell>
                  <TableCell>{Object.keys(v.custom_presets).join(", ") || "—"}</TableCell>
                  <TableCell className="text-text-muted">{v.notes || "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
        </Table>
      </Section>

      <Section
        id="consent"
        title="Consentimiento"
        description={latest.owner ? `Dueño: ${latest.owner}.` : "Sin dueño indicado."}
        action={<RevokeDialog voice={voice} />}
      >
        <Card className="p-4">
          {latest.consent_file ? (
            <MediaPreview asset={latest.consent_file} />
          ) : (
            <p className="text-text-muted">Esta versión no tiene documento de consentimiento (es opcional).</p>
          )}
        </Card>
      </Section>
    </>
  );
}
