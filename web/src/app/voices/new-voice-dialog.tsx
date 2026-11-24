"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { AudioPlayer, type AudioAnalysis } from "@/components/studio/audio-player";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input, Label, Textarea } from "@/components/ui/field";
import { FileDrop } from "@/components/ui/file-drop";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { invalidate } from "@/lib/use-api";

const ACCENTS = [
  { value: "es-ES", label: "Español de España (es-ES)" },
  { value: "es-LATAM", label: "Español latinoamericano (es-LATAM)" },
  { value: "es-MX", label: "Español de México (es-MX)" },
  { value: "pt-BR", label: "Portugués de Brasil (pt-BR)" },
  { value: "pt-PT", label: "Portugués de Portugal (pt-PT)" },
  { value: "en", label: "Otro idioma (modelo multilingüe general)" },
];
const MB = 1024 * 1024;

const schema = z.object({
  voice_id: z.string().regex(/^[a-z0-9][a-z0-9-]{1,47}$/, "Minúsculas, números y guiones (2-48), p. ej. ana-garcia"),
  display_name: z.string().trim().min(1, "Pon un nombre visible"),
  owner: z.string().trim().min(1, "Indica quién es el dueño de la voz"),
  accent: z.string().min(1),
  notes: z.string(),
  reference: z.array(z.instanceof(File)).length(1, "Sube la grabación de referencia"),
  consent: z.array(z.instanceof(File)).length(1, "Sube el consentimiento firmado"),
  consent_confirmed: z.literal(true, { error: "Confírmalo para poder clonar la voz" }),
});
type Values = z.infer<typeof schema>;

/** Comprobaciones en vivo de la referencia (en el navegador; el servidor vuelve a medir). */
function referenceChecks(a: AudioAnalysis): { ok: boolean; text: string }[] {
  return [
    { ok: a.duration >= 10 && a.duration <= 30, text: `Dura ${a.duration.toFixed(1)} s (ideal 10-30 s de voz continua)` },
    { ok: a.sampleRate >= 44100, text: `${(a.sampleRate / 1000).toFixed(1)} kHz (mínimo 44.1 kHz)` },
    { ok: a.channels === 1, text: a.channels === 1 ? "Mono" : `${a.channels} canales: mejor mono` },
    { ok: a.truePeak < -1, text: `Pico ${a.truePeak.toFixed(1)} dBTP (${a.truePeak < -1 ? "sin saturar" : "posible saturación"})` },
  ];
}

export function NewVoiceDialog() {
  const router = useRouter();
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [progress, setProgress] = useState<number>();
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();
  const [analysis, setAnalysis] = useState<AudioAnalysis>();
  const [refUrl, setRefUrl] = useState<string>();

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: { voice_id: "", display_name: "", owner: "", accent: "es-ES", notes: "", reference: [], consent: [] },
  });
  const { register, control, handleSubmit, formState } = form;
  const err = formState.errors;

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: queda en el historial");
      return;
    }
    setWhoError(undefined);
    setFailure(undefined);
    const fd = new FormData();
    fd.set("voice_id", v.voice_id);
    fd.set("display_name", v.display_name.trim());
    fd.set("owner", v.owner.trim());
    fd.set("accent", v.accent);
    fd.set("language", v.accent.split("-")[0]);
    fd.set("notes", v.notes);
    fd.set("consent_confirmed", "true");
    fd.set("reference", v.reference[0]);
    fd.set("consent", v.consent[0]);
    try {
      const res = await api.createVoice(fd, setProgress);
      invalidate("voices");
      setOpen(false);
      router.push(`/voices/${encodeURIComponent(res.id)}${res.warnings.length ? "?avisos=1" : ""}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // el formulario conserva los datos
    } finally {
      setProgress(undefined);
    }
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus className="size-4" aria-hidden />
          Nueva voz
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Nueva voz"
        description="Clonar una voz exige el consentimiento firmado de su dueño. La referencia y el consentimiento quedan en bronze (inmutable) como versión 1."
      >
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
          <fieldset className="flex flex-col gap-4">
            <legend className="mb-2 text-lead font-medium">1. Referencia</legend>
            <Controller
              control={control}
              name="reference"
              render={({ field }) => (
                <Field
                  label="Grabación de referencia"
                  hint="10-30 s de voz limpia, sin música ni reverberación. WAV, FLAC, MP3, M4A u OGG (máx. 50 MB). Se puede optimizar después."
                  error={err.reference?.message}
                >
                  {(a) => (
                    <FileDrop
                      {...a}
                      files={field.value}
                      onChange={(files) => {
                        field.onChange(files);
                        setAnalysis(undefined);
                        if (refUrl) URL.revokeObjectURL(refUrl);
                        setRefUrl(files[0] ? URL.createObjectURL(files[0]) : undefined);
                      }}
                      accept="audio/*,.wav,.flac,.mp3,.m4a,.ogg"
                      maxBytes={50 * MB}
                      prompt="Arrastra la grabación o elígela"
                    />
                  )}
                </Field>
              )}
            />
            {refUrl && (
              <div className="flex flex-col gap-3 rounded-md border border-border p-3">
                <AudioPlayer src={refUrl} label="la referencia" onAnalysis={setAnalysis} />
                {analysis && (
                  <ul className="grid gap-1 sm:grid-cols-2" aria-label="Comprobaciones de la referencia">
                    {referenceChecks(analysis).map((c) => (
                      <li key={c.text} className={c.ok ? "text-caption text-status-done-fg" : "text-caption text-status-awaiting-fg"}>
                        {c.ok ? "✓" : "!"} {c.text}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </fieldset>

          <fieldset className="flex flex-col gap-4">
            <legend className="mb-2 text-lead font-medium">2. Consentimiento</legend>
            <Controller
              control={control}
              name="consent"
              render={({ field }) => (
                <Field label="Consentimiento firmado" hint="PDF o foto del documento (máx. 10 MB)." error={err.consent?.message}>
                  {(a) => (
                    <FileDrop
                      {...a}
                      files={field.value}
                      onChange={field.onChange}
                      accept="application/pdf,image/png,image/jpeg,.pdf,.png,.jpg,.jpeg"
                      maxBytes={10 * MB}
                      prompt="Arrastra el consentimiento o elígelo"
                    />
                  )}
                </Field>
              )}
            />
            <Controller
              control={control}
              name="consent_confirmed"
              render={({ field }) => (
                <div className="flex flex-col gap-1">
                  <div className="flex items-start gap-3">
                    <Checkbox
                      id="consent-ok"
                      checked={field.value === true}
                      onCheckedChange={(on) => field.onChange(on === true ? true : undefined)}
                      aria-invalid={Boolean(err.consent_confirmed)}
                    />
                    <Label htmlFor="consent-ok" className="font-normal">
                      El dueño de esta voz ha firmado que se clone y se use en producciones de este estudio.
                    </Label>
                  </div>
                  {err.consent_confirmed && (
                    <p role="alert" className="text-caption text-danger">
                      {err.consent_confirmed.message}
                    </p>
                  )}
                </div>
              )}
            />
          </fieldset>

          <fieldset className="flex flex-col gap-4">
            <legend className="mb-2 text-lead font-medium">3. Datos</legend>
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Id" hint="Fijo para siempre: lo citan las locuciones." error={err.voice_id?.message}>
                {(a) => <Input {...a} {...register("voice_id")} className="font-mono" autoComplete="off" />}
              </Field>
              <Field label="Nombre visible" error={err.display_name?.message}>
                {(a) => <Input {...a} {...register("display_name")} />}
              </Field>
              <Field label="Dueño de la voz" hint="Quien firma el consentimiento." error={err.owner?.message}>
                {(a) => <Input {...a} {...register("owner")} />}
              </Field>
              <Controller
                control={control}
                name="accent"
                render={({ field }) => (
                  <Field label="Acento" hint="Decide el modelo de Chatterbox.">
                    {(a) => <Select {...a} value={field.value} onValueChange={field.onChange} options={ACCENTS} />}
                  </Field>
                )}
              />
            </div>
            <Field label="Notas">{(a) => <Textarea {...a} {...register("notes")} rows={2} />}</Field>
            <WhoField who={who} error={whoError} />
          </fieldset>

          {failure && <ErrorState title="No se pudo registrar la voz" message={failure} />}
          <DialogFooter>
            {progress !== undefined && (
              <p className="mr-auto text-caption text-text-muted" aria-live="polite">
                Subiendo… {Math.round(progress * 100)} %
              </p>
            )}
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={!formState.isValid || formState.isSubmitting}>
              {formState.isSubmitting ? "Registrando…" : "Registrar voz"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
