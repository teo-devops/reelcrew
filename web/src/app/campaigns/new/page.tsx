"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Controller, useFieldArray, useForm } from "react-hook-form";
import { z } from "zod";
import { AppShell } from "@/components/studio/app-shell";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox, Switch } from "@/components/ui/checkbox";
import { Field, Input, Label, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { EDIT_LABEL, INTENSITY_LABEL, platformLabel, TREATMENT_LABEL } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { UploadMaterialDialog } from "@/components/studio/upload-material-dialog";

/** Esquema del formulario (espejo de Brief / VideoTopic / VideoTreatments en studio/models.py). */
const treatments = z.object({
  edit: z.enum(["auto", "new_edit", "keep_edit"]),
  captions: z.boolean(),
  motion: z.boolean(),
  voiceover: z.boolean(),
  genai: z.boolean(),
  images: z.boolean(),
  grade_mix: z.boolean(),
  resolve_session: z.boolean(),
  intensity: z.enum(["light", "medium", "full"]),
});
const video = z
  .object({
    title: z.string().trim().min(1, "Pon un título al vídeo"),
    topic: z.string().trim().min(1, "¿De qué trata este vídeo?"),
    notes: z.string(),
    platforms: z.array(z.string()).min(1, "Elige al menos una plataforma"),
    assets: z.array(z.string()),
    language: z.enum(["es", "en"]),
    voice_id: z.string(), // "" = la voz de la campaña
    style_reference: z.string(), // "" = el estilo de la campaña
    treatments,
  })
  .superRefine((v, ctx) => {
    if (v.treatments.edit === "keep_edit" && !v.assets.length)
      ctx.addIssue({
        code: "custom",
        path: ["treatments", "edit"],
        message: "Para mantener tu montaje, marca o sube el vídeo en Material.",
      });
  });
const schema = z.object({
  title: z.string().trim().min(1, "Pon un título a la campaña"),
  objective: z.string().trim().min(1, "Describe el objetivo"),
  audience: z.string(),
  brand: z.string(),
  voice_id: z.string(),
  style_reference: z.string(),
  tone: z.string(),
  deadline: z.string(),
  constraints: z.string(),
  require_human_gates: z.boolean(),
  videos: z.array(video).min(1, "La campaña necesita al menos un vídeo"),
});
type FormValues = z.infer<typeof schema>;

const emptyVideo = (): FormValues["videos"][number] => ({
  title: "",
  topic: "",
  notes: "",
  platforms: [],
  assets: [],
  language: "es",
  voice_id: "",
  style_reference: "",
  treatments: {
    edit: "auto",
    captions: false,
    motion: false,
    voiceover: false,
    genai: false,
    images: false,
    grade_mix: false,
    resolve_session: false,
    intensity: "medium",
  },
});
const EDIT_OPTIONS = Object.entries(EDIT_LABEL).map(([value, label]) => ({
  value,
  label,
}));
const INTENSITY_OPTIONS = Object.entries(INTENSITY_LABEL).map(([value, label]) => ({ value, label }));
const TREATMENT_KEYS = Object.keys(TREATMENT_LABEL) as (keyof typeof TREATMENT_LABEL)[];
const LANGUAGES = [
  { value: "es", label: "Español" },
  { value: "en", label: "English" },
];
const INHERIT = "inherit";

function toBrief(v: FormValues, kinds: Record<string, string>) {
  const platforms = [...new Set(v.videos.flatMap((x) => x.platforms))];
  return {
    title: v.title.trim(),
    objective: v.objective.trim(),
    audience: v.audience.trim(),
    brand: v.brand.trim() || "default",
    voice_id: v.voice_id,
    style_reference: v.style_reference,
    tone: v.tone.trim(),
    deadline: v.deadline ? new Date(v.deadline).toISOString() : null,
    constraints: v.constraints.split("\n").map((s) => s.trim()).filter(Boolean),
    require_human_gates: v.require_human_gates,
    platforms,
    videos: v.videos.map((x) => ({
      title: x.title.trim(),
      topic: x.topic.trim(),
      notes: x.notes.trim(),
      platforms: x.platforms,
      language: x.language,
      voice_id: x.voice_id,
      style_reference: x.style_reference,
      treatments: x.treatments,
      source_assets: x.assets.map((path) => ({ layer: "bronze", path, kind: kinds[path] ?? "other" })),
    })),
  };
}

/** useSearchParams (?style= desde la ficha de una referencia) exige un límite de Suspense en una página estática. */
export default function NewCampaignPage() {
  return (
    <Suspense fallback={<AppShell><LoadingState rows={6} /></AppShell>}>
      <NewCampaignView />
    </Suspense>
  );
}

function NewCampaignView() {
  const router = useRouter();
  // «Usar en una campaña nueva» desde la ficha de una referencia: /campaigns/new?style={ref_id}
  const styleFromUrl = useSearchParams().get("style") ?? "";
  const platforms = useApi(api.platforms);
  const assets = useApi(() => api.assets());
  const voices = useApi(api.voices, [], { key: "voices", refetchOnFocus: false });
  const references = useApi(api.references, [], { key: "references", refetchOnFocus: false });
  const referenceOptions = [
    { value: "none", label: "Sin referencia" },
    ...(references.data ?? [])
      .filter((r) => r.measured)
      .map((r) => ({ value: r.ref_id, label: r.analyzed ? r.name : `${r.name} (solo medida)` })),
  ];
  const kits = useApi(api.brandKits, [], { key: "brand-kits", refetchOnFocus: false });
  const services = useApi(api.services, [], { key: "services", refetchOnFocus: false });
  // «Terminar en Resolve conmigo» solo si la instalación tiene estación para la sesión (ADR-0010)
  const resolveSession = services.data?.services.some((s) => s.id === "resolve" && s.session) ?? false;
  const treatmentKeys = TREATMENT_KEYS.filter((k) => k !== "resolve_session" || resolveSession);
  const voiceOptions = [
    { value: "none", label: "Sin locución generada" },
    ...(voices.data ?? []).filter((x) => !x.error).map((x) => ({ value: x.id, label: `${x.display_name} (${x.accent})` })),
  ];
  const [failure, setFailure] = useState<string>();

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: {
      title: "",
      objective: "",
      audience: "",
      brand: "",
      voice_id: "",
      style_reference: styleFromUrl,
      tone: "",
      deadline: "",
      constraints: "",
      require_human_gates: true,
      videos: [emptyVideo()],
    },
  });
  const { register, control, handleSubmit, formState, setValue, watch } = form;
  const styleMissing = Boolean(styleFromUrl && references.data && !referenceOptions.some((o) => o.value === styleFromUrl));
  useEffect(() => {
    if (styleMissing) setValue("style_reference", ""); // el enlace apuntaba a una referencia no disponible
  }, [styleMissing, setValue]);
  const videos = useFieldArray({ control, name: "videos" });
  const err = formState.errors;

  const onSubmit = handleSubmit(async (values) => {
    setFailure(undefined);
    try {
      const kinds = Object.fromEntries((assets.data ?? []).map((a) => [a.path, a.kind]));
      const { campaign_id } = await api.submit(toBrief(values, kinds));
      router.push(`/campaigns/${encodeURIComponent(campaign_id)}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // los datos del formulario se conservan
    }
  });

  return (
    <AppShell>
      <h1 className="text-title font-medium">Nueva campaña</h1>

      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-8">
        <Card className="flex flex-col gap-6">
          <h2 className="text-section font-medium">Datos de la campaña</h2>
          <Field label="Título" error={err.title?.message}>
            {(a) => <Input {...a} {...register("title")} />}
          </Field>
          <Field label="Objetivo" hint="Qué debe pensar, sentir o hacer la audiencia." error={err.objective?.message}>
            {(a) => <Textarea {...a} {...register("objective")} rows={3} />}
          </Field>
          <div className="grid gap-6 md:grid-cols-2">
            <Field label="Audiencia">{(a) => <Input {...a} {...register("audience")} />}</Field>
            <Controller
              control={control}
              name="brand"
              render={({ field }) => (
                <Field
                  label="Marca"
                  hint={
                    kits.error
                      ? "No se pudieron leer los brand kits."
                      : "Brand kit de la campaña: se fija su última versión al lanzar."
                  }
                >
                  {(a) => (
                    <Select
                      {...a}
                      value={field.value || "default"}
                      onValueChange={(v) => field.onChange(v === "default" ? "" : v)}
                      options={[
                        { value: "default", label: "Sin kit propio" },
                        ...(kits.data ?? []).map((k) => ({
                          value: k.id,
                          label: `${k.name} (${k.version ? `v${k.version}` : "sin publicar"})`,
                        })),
                      ]}
                      disabled={kits.loading && !kits.data}
                    />
                  )}
                </Field>
              )}
            />
            <Controller
              control={control}
              name="voice_id"
              render={({ field }) => (
                <Field
                  label="Voz de la locución"
                  hint={voices.error ? "No se pudo leer la biblioteca de voces." : "Voz de la biblioteca para la voz en off generada. Cada vídeo puede elegir otra (p. ej. una en inglés)."}
                >
                  {(a) => (
                    <Select
                      {...a}
                      value={field.value || "none"}
                      onValueChange={(v) => field.onChange(v === "none" ? "" : v)}
                      options={voiceOptions}
                      disabled={voices.loading && !voices.data}
                    />
                  )}
                </Field>
              )}
            />
            <Controller
              control={control}
              name="style_reference"
              render={({ field }) => (
                <Field
                  label="Estilo de referencia"
                  hint={
                    references.error
                      ? "No se pudieron leer las referencias."
                      : styleMissing
                        ? "La referencia del enlace no está disponible (archivada o aún sin medir): elige otra o ninguna."
                        : "Un vídeo de Biblioteca → Referencias cuyo estilo quieres seguir: su ritmo, sus subtítulos y su línea gráfica guían el montaje y el grafismo."
                  }
                >
                  {(a) => (
                    <Select
                      {...a}
                      value={field.value || "none"}
                      onValueChange={(v) => field.onChange(v === "none" ? "" : v)}
                      options={referenceOptions}
                      disabled={references.loading && !references.data}
                    />
                  )}
                </Field>
              )}
            />
            <Field label="Tono">{(a) => <Input {...a} {...register("tone")} />}</Field>
            <Field label="Fecha límite">{(a) => <Input {...a} type="datetime-local" {...register("deadline")} />}</Field>
          </div>
          <Field label="Restricciones" hint="Una por línea.">
            {(a) => <Textarea {...a} {...register("constraints")} rows={3} />}
          </Field>
          <Controller
            control={control}
            name="require_human_gates"
            render={({ field }) => (
              <div className="flex items-center gap-3">
                <Switch id="gates" checked={field.value} onCheckedChange={field.onChange} />
                <Label htmlFor="gates">Requiere aprobación humana</Label>
              </div>
            )}
          />
        </Card>

        <section aria-labelledby="videos-title" className="flex flex-col gap-4">
          <div className="flex items-center justify-between gap-4">
            <h2 id="videos-title" className="text-section font-medium">
              Vídeos
            </h2>
            <Button variant="secondary" size="sm" onClick={() => videos.append(emptyVideo())}>
              <Plus className="size-4" aria-hidden />
              Añadir vídeo
            </Button>
          </div>
          {(platforms.loading || assets.loading) && <LoadingState rows={1} />}
          {platforms.error && (
            <ErrorState title="No se pudieron cargar las plataformas" message={platforms.error.message} onRetry={platforms.retry} />
          )}
          {assets.error && (
            <ErrorState title="No se pudo listar el material" message={assets.error.message} onRetry={assets.retry} />
          )}

          {videos.fields.map((f, i) => {
            const ve = err.videos?.[i];
            return (
              <Card key={f.id}>
                <fieldset className="flex flex-col gap-6">
                  <legend className="sr-only">Vídeo {i + 1}</legend>
                  <div className="flex items-center justify-between gap-4">
                    <h3 aria-hidden className="text-lead font-medium">
                      Vídeo {i + 1}
                    </h3>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={videos.fields.length === 1}
                      onClick={() => videos.remove(i)}
                    >
                      <Trash2 className="size-4" aria-hidden />
                      Quitar<span className="sr-only"> el vídeo {i + 1}</span>
                    </Button>
                  </div>
                  <div className="grid gap-6 md:grid-cols-2">
                    <Field label="Título" error={ve?.title?.message}>
                      {(a) => <Input {...a} {...register(`videos.${i}.title`)} />}
                    </Field>
                    <Field label="Temática" error={ve?.topic?.message}>
                      {(a) => <Input {...a} {...register(`videos.${i}.topic`)} />}
                    </Field>
                  </div>
                  <Field label="Notas">{(a) => <Textarea {...a} {...register(`videos.${i}.notes`)} rows={2} />}</Field>

                  <div className="grid gap-6 md:grid-cols-2">
                    <Controller
                      control={control}
                      name={`videos.${i}.language`}
                      render={({ field }) => (
                        <Field label="Idioma" hint="Locución, copy y subtítulos de este vídeo.">
                          {(a) => (
                            <Select
                              {...a}
                              value={field.value}
                              onValueChange={(v) => {
                                field.onChange(v);
                                setValue(`videos.${i}.voice_id`, ""); // la voz elegida era de otro idioma
                              }}
                              options={LANGUAGES}
                            />
                          )}
                        </Field>
                      )}
                    />
                    <Controller
                      control={control}
                      name={`videos.${i}.voice_id`}
                      render={({ field }) => (
                        <Field
                          label="Voz de este vídeo"
                          hint={
                            voices.error
                              ? "No se pudo leer la biblioteca de voces."
                              : "Las voces de su idioma. Por defecto, la de la campaña."
                          }
                        >
                          {(a) => (
                            <Select
                              {...a}
                              value={field.value || INHERIT}
                              onValueChange={(v) => field.onChange(v === INHERIT ? "" : v)}
                              disabled={voices.loading && !voices.data}
                              options={[
                                { value: INHERIT, label: "La de la campaña" },
                                ...(voices.data ?? [])
                                  .filter((x) => !x.error && x.language === watch(`videos.${i}.language`))
                                  .map((x) => ({ value: x.id, label: `${x.display_name} (${x.accent})` })),
                              ]}
                            />
                          )}
                        </Field>
                      )}
                    />
                    <Controller
                      control={control}
                      name={`videos.${i}.style_reference`}
                      render={({ field }) => (
                        <Field
                          className="md:col-span-2"
                          label="Estilo de este vídeo"
                          hint={references.error ? "No se pudieron leer las referencias." : "Por defecto, el de la campaña."}
                        >
                          {(a) => (
                            <Select
                              {...a}
                              value={field.value || INHERIT}
                              onValueChange={(v) => field.onChange(v === INHERIT ? "" : v)}
                              disabled={references.loading && !references.data}
                              options={[{ value: INHERIT, label: "El de la campaña" }, ...referenceOptions.slice(1)]}
                            />
                          )}
                        </Field>
                      )}
                    />
                  </div>

                  <Controller
                    control={control}
                    name={`videos.${i}.platforms`}
                    render={({ field }) => (
                      <fieldset
                        className="flex flex-col gap-2"
                        aria-describedby={ve?.platforms ? `v${i}-platforms-error` : undefined}
                      >
                        <legend className="text-body font-medium">Plataformas</legend>
                        {platforms.data && (
                          <div className="flex flex-wrap gap-4">
                            {platforms.data?.map((p) => {
                              const id = `v${i}-p-${p.id}`;
                              return (
                                <div key={p.id} className="flex items-center gap-2">
                                  <Checkbox
                                    id={id}
                                    checked={field.value.includes(p.id)}
                                    aria-invalid={Boolean(ve?.platforms)}
                                    onCheckedChange={(on) =>
                                      field.onChange(on ? [...field.value, p.id] : field.value.filter((x) => x !== p.id))
                                    }
                                  />
                                  <Label htmlFor={id} className="font-normal">
                                    {platformLabel(p.id)} <span className="text-text-muted">{p.aspect}</span>
                                  </Label>
                                </div>
                              );
                            })}
                          </div>
                        )}
                        {ve?.platforms && (
                          <p id={`v${i}-platforms-error`} role="alert" className="text-caption text-danger">
                            {ve.platforms.message}
                          </p>
                        )}
                      </fieldset>
                    )}
                  />

                  <Controller
                    control={control}
                    name={`videos.${i}.assets`}
                    rules={{ deps: [`videos.${i}.treatments.edit`] }} // «Mantener mi montaje» depende del material
                    render={({ field }) => (
                      <fieldset className="flex flex-col gap-2">
                        <legend className="text-body font-medium">Material (bronze)</legend>
                        <div>
                          <UploadMaterialDialog
                            size="sm"
                            variant="secondary"
                            onUploaded={(up) => {
                              void assets.retry();
                              field.onChange([...new Set([...field.value, ...up.map((x) => x.path)])]);
                            }}
                          />
                        </div>
                        {!assets.data ? null : !assets.data.length ? (
                          <p className="text-text-muted">No hay material en bronze todavía. Súbelo con «Subir material».</p>
                        ) : (
                          <ul className="flex max-h-48 flex-col gap-2 overflow-y-auto rounded-md border border-border p-3">
                            {assets.data.map((a) => {
                              const id = `v${i}-a-${a.path}`;
                              return (
                                <li key={a.path} className="flex items-center gap-2">
                                  <Checkbox
                                    id={id}
                                    checked={field.value.includes(a.path)}
                                    onCheckedChange={(on) =>
                                      field.onChange(on ? [...field.value, a.path] : field.value.filter((x) => x !== a.path))
                                    }
                                  />
                                  <Label htmlFor={id} className="font-mono text-caption font-normal">
                                    {a.path}
                                  </Label>
                                </li>
                              );
                            })}
                          </ul>
                        )}
                      </fieldset>
                    )}
                  />

                  <fieldset className="flex flex-col gap-4" aria-describedby={`v${i}-treat-hint`}>
                    <legend className="text-body font-medium">Qué hacer con este vídeo</legend>
                    <p id={`v${i}-treat-hint`} className="text-caption text-text-muted">
                      Lo que marques se hará seguro; lo demás lo decide la IA según el objetivo.
                    </p>
                    <div className="grid gap-6 md:grid-cols-2">
                      <Controller
                        control={control}
                        name={`videos.${i}.treatments.edit`}
                        render={({ field }) => (
                          <Field
                            label="Montaje"
                            hint="«Mantener mi montaje» respeta tu vídeo y añade todo encima, sin cortes ni color."
                            error={ve?.treatments?.edit?.message}
                          >
                            {(a) => <Select {...a} value={field.value} onValueChange={field.onChange} options={EDIT_OPTIONS} />}
                          </Field>
                        )}
                      />
                      <Controller
                        control={control}
                        name={`videos.${i}.treatments.intensity`}
                        render={({ field }) => (
                          <Field label="Intensidad" hint="Ligero pule lo que hay; a fondo lo rehace con IA.">
                            {(a) => (
                              <Select {...a} value={field.value} onValueChange={field.onChange} options={INTENSITY_OPTIONS} />
                            )}
                          </Field>
                        )}
                      />
                    </div>
                    <div className="flex flex-wrap gap-4">
                      {treatmentKeys.map((k) => {
                        const id = `v${i}-t-${k}`;
                        return (
                          <Controller
                            key={k}
                            control={control}
                            name={`videos.${i}.treatments.${k}`}
                            render={({ field }) => (
                              <div className="flex items-center gap-2">
                                <Checkbox id={id} checked={field.value} onCheckedChange={(on) => field.onChange(on === true)} />
                                <Label htmlFor={id} className="font-normal">
                                  {TREATMENT_LABEL[k]}
                                </Label>
                              </div>
                            )}
                          />
                        );
                      })}
                    </div>
                  </fieldset>
                </fieldset>
              </Card>
            );
          })}
        </section>

        {failure && <ErrorState title="No se pudo lanzar la campaña" message={failure} />}
        <div className="flex flex-wrap items-center gap-4">
          <Button
            type="submit"
            disabled={!formState.isValid || formState.isSubmitting}
            aria-describedby={!formState.isValid ? "submit-hint" : undefined}
          >
            {formState.isSubmitting ? "Lanzando…" : "Lanzar campaña"}
          </Button>
          {!formState.isValid && (
            <p id="submit-hint" className="text-caption text-text-muted">
              Completa título y objetivo de la campaña, y título, temática y al menos una plataforma de cada vídeo; si eliges
              «Mantener mi montaje», marca su vídeo en Material.
            </p>
          )}
        </div>
      </form>
    </AppShell>
  );
}
