"use client";
import { Check, Clapperboard, Lightbulb, type LucideIcon, Scissors } from "lucide-react";
import { Controller, type UseFormReturn } from "react-hook-form";
import { Guide } from "@/components/studio/guide";
import { Slate } from "@/components/studio/slate";
import { StepTimeline } from "@/components/studio/step-timeline";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Term } from "@/components/studio/term";
import { UploadMaterialDialog } from "@/components/studio/upload-material-dialog";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input, Label, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { INTENTS, type Intent, LANGUAGES } from "@/lib/brief";
import { CREATIVE_STEPS, EDIT_LABEL, INTENSITY_LABEL, platformLabel, TREATMENT_LABEL } from "@/lib/format";
import type { BrandKit, LakeAsset, Platform, ReferenceCard, Voice } from "@/lib/types";
import { cn } from "@/lib/utils";
import type { CreateValues } from "./page";

type Form = UseFormReturn<CreateValues>;
const INTENT_ICON: Record<Intent, LucideIcon> = { polish: Scissors, remix: Clapperboard, idea: Lightbulb };

/** Qué hace cada tratamiento, en una frase (lo que la persona espera ver en su vídeo). */
const TREATMENT_HELP: Record<keyof typeof TREATMENT_LABEL, string> = {
  captions: "Texto de lo que se dice, palabra a palabra, fuera de las zonas que tapa la red.",
  motion: "Rótulos, títulos y animaciones con tu marca, sincronizados con la voz.",
  voiceover: "Una voz de la biblioteca lee el guion.",
  genai: "Planos creados con IA donde falte material.",
  images: "Portada y fotogramas para la publicación.",
  grade_mix: "Color corregido y sonido limpio a volumen de red.",
  resolve_session: "Abres el proyecto en Resolve y terminas el acabado con el estudio.",
};

/**
 * Teclado de un grupo de opciones (patrón radiogroup): una sola parada de Tab (la elegida, o la primera) y las
 * flechas cambian de opción y llevan el foco a la nueva.
 */
function radioNav<T extends string>(values: readonly T[], value: T, onChange: (v: T) => void) {
  const current = values.includes(value) ? value : values[0];
  return (v: T) => ({
    "data-value": v,
    tabIndex: v === current ? 0 : -1,
    onKeyDown: (e: React.KeyboardEvent<HTMLButtonElement>) => {
      const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
      if (!step) return;
      e.preventDefault();
      const next = values[(values.indexOf(v) + step + values.length) % values.length];
      onChange(next);
      const group = e.currentTarget.closest('[role="radiogroup"]');
      (group?.querySelector(`[data-value="${CSS.escape(next)}"]`) as HTMLElement | null)?.focus();
    },
  });
}

/** Tarjeta seleccionable (radio o casilla): el borde y la marca de tally dicen cuál está elegida. */
function Choice({
  selected,
  children,
  className,
  ...p
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { selected: boolean }) {
  return (
    <button
      type="button"
      className={cn(
        "relative flex cursor-pointer flex-col gap-2 rounded-lg border bg-surface p-4 text-left transition-colors",
        selected ? "border-primary" : "border-border hover:border-text-muted",
        className,
      )}
      {...p}
    >
      {selected && (
        <span aria-hidden className="absolute top-3 right-3 inline-flex size-5 items-center justify-center rounded-sm bg-primary text-on-primary">
          <Check className="size-3" />
        </span>
      )}
      {children}
    </button>
  );
}

/* ---------------------------------------------------------------- 1. Material */
export function StepMaterial({
  form,
  assets,
  onUploaded,
}: {
  form: Form;
  assets: { data?: LakeAsset[]; error?: Error; loading: boolean; retry: () => void };
  onUploaded: (paths: string[]) => void;
}) {
  const { control, watch, formState } = form;
  const intent = watch("intent");
  const videos = (assets.data ?? []).filter((a) => a.kind === "video" || a.kind === "image");
  return (
    <div className="flex flex-col gap-8">
      <Controller
        control={control}
        name="intent"
        render={({ field }) => (
          <fieldset className="flex flex-col gap-3">
            <legend className="mb-3 text-lead font-semibold">Cómo empiezas</legend>
            <div role="radiogroup" aria-label="Cómo empiezas" className="grid gap-3 md:grid-cols-3">
              {(Object.keys(INTENTS) as Intent[]).map((k, _i, all) => {
                const Icon = INTENT_ICON[k];
                return (
                  <Choice
                    key={k}
                    {...radioNav(all, field.value, field.onChange)(k)}
                    role="radio"
                    aria-checked={field.value === k}
                    selected={field.value === k}
                    onClick={() => field.onChange(k)}
                  >
                    <Icon aria-hidden className="size-5 text-primary" />
                    <span className="pr-6 font-semibold">{INTENTS[k].title}</span>
                    <span className="text-caption text-text-muted">{INTENTS[k].text}</span>
                  </Choice>
                );
              })}
            </div>
          </fieldset>
        )}
      />

      <Controller
        control={control}
        name="assets"
        render={({ field }) => (
          <fieldset className="flex flex-col gap-3">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <legend className="text-lead font-semibold">
                {INTENTS[intent].needsMaterial ? "Tu material" : "Tu material (opcional)"}
              </legend>
              <UploadMaterialDialog
                size="sm"
                variant="secondary"
                onUploaded={(up) => {
                  onUploaded(up.map((a) => a.path));
                  field.onChange([...new Set([...field.value, ...up.filter((a) => a.kind === "video" || a.kind === "image").map((a) => a.path)])]);
                }}
              />
            </div>
            <p className="text-caption text-text-muted">
              {intent === "polish"
                ? "Elige el vídeo ya montado."
                : intent === "remix"
                  ? "Elige los clips que quieres usar; el estudio escoge los mejores momentos."
                  : "Si tienes fotos o clips que deban salir, elígelos; si no, el estudio genera las imágenes."}
            </p>
            {formState.errors.assets && (
              <p role="alert" className="text-caption text-danger">
                {formState.errors.assets.message}
              </p>
            )}
            {assets.loading && !assets.data ? (
              <LoadingState rows={2} />
            ) : assets.error && !assets.data ? (
              <ErrorState title="No se pudo leer tu material" message={assets.error.message} onRetry={assets.retry} />
            ) : !videos.length ? (
              <EmptyState message="Aún no hay material. Súbelo con «Subir material»: vídeos del móvil o la cámara, fotos o audio." />
            ) : (
              <ul className="grid grid-cols-3 gap-3 sm:grid-cols-4 xl:grid-cols-6">
                {videos.map((a) => {
                  const on = field.value.includes(a.path);
                  const name = a.path.split("/").pop() ?? a.path;
                  return (
                    <li key={a.path}>
                      <button
                        type="button"
                        role="checkbox"
                        aria-checked={on}
                        aria-label={name}
                        onClick={() => field.onChange(on ? field.value.filter((p) => p !== a.path) : [...field.value, a.path])}
                        className={cn(
                          "relative flex w-full cursor-pointer flex-col gap-1 rounded-lg p-1 text-left transition-colors",
                          on ? "bg-surface ring-2 ring-primary" : "hover:bg-surface",
                        )}
                      >
                        <Slate src={a.url} kind={a.kind === "video" ? "video" : "image"} className="pointer-events-none" />
                        <span className="truncate px-1 text-caption">{name}</span>
                        {on && (
                          <span aria-hidden className="absolute top-2 right-2 inline-flex size-5 items-center justify-center rounded-sm bg-primary text-on-primary">
                            <Check className="size-3" />
                          </span>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </fieldset>
        )}
      />
    </div>
  );
}

/* ---------------------------------------------------------------- 2. Qué quieres */
export function StepIdea({ form, platforms }: { form: Form; platforms?: Platform[] }) {
  const { register, control, formState } = form;
  const err = formState.errors;
  return (
    <div className="flex flex-col gap-6">
      <Field label="Título" hint="Para reconocerlo en tus vídeos. No sale en el vídeo." error={err.title?.message}>
        {(a) => <Input {...a} {...register("title")} autoComplete="off" />}
      </Field>
      <Field
        label="De qué trata"
        hint="En una o dos frases, lo que cuenta el vídeo. Es lo que más ayuda al estudio."
        error={err.topic?.message}
      >
        {(a) => <Textarea {...a} {...register("topic")} rows={3} />}
      </Field>
      <Field label="Qué debe conseguir (opcional)" hint="Qué debe pensar, sentir o hacer quien lo vea: apuntarse, comprar, compartir…">
        {(a) => <Input {...a} {...register("objective")} autoComplete="off" />}
      </Field>
      <Controller
        control={control}
        name="platforms"
        render={({ field }) => (
          <fieldset className="flex flex-col gap-3">
            <legend className="mb-1 font-semibold">Dónde se publica</legend>
            <p className="text-caption text-text-muted">
              Cada red sale con su formato y respetando su{" "}
              <Term explain="La parte de la pantalla que tapan los botones y textos de la app. El estudio no pone ahí texto ni caras.">
                safe zone
              </Term>
              .
            </p>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {(platforms ?? []).map((p) => {
                const on = field.value.includes(p.id);
                return (
                  <Choice
                    key={p.id}
                    role="checkbox"
                    aria-checked={on}
                    selected={on}
                    onClick={() => field.onChange(on ? field.value.filter((x) => x !== p.id) : [...field.value, p.id])}
                    className="flex-row items-center gap-3"
                  >
                    <span
                      aria-hidden
                      className="shrink-0 rounded-sm border border-text-muted"
                      // El rectángulo tiene la proporción de la red: dato de la plataforma
                      style={{ aspectRatio: `${p.resolution[0]} / ${p.resolution[1]}`, height: p.resolution[0] > p.resolution[1] ? 20 : 28 }}
                    />
                    <span className="flex flex-col">
                      <span className="font-semibold">{platformLabel(p.id)}</span>
                      <span className="font-mono text-caption text-text-muted">{p.aspect}</span>
                    </span>
                  </Choice>
                );
              })}
            </div>
            {err.platforms && (
              <p role="alert" className="text-caption text-danger">
                {err.platforms.message}
              </p>
            )}
          </fieldset>
        )}
      />
      <Controller
        control={control}
        name="language"
        render={({ field }) => (
          <Field label="Idioma" hint="De la voz, los subtítulos y el texto del vídeo.">
            {(a) => <Select {...a} value={field.value} onValueChange={field.onChange} options={[...LANGUAGES]} />}
          </Field>
        )}
      />
    </div>
  );
}

/* ---------------------------------------------------------------- 3. Estilo */
export function StepStyle({
  form,
  references,
  kits,
  voices,
}: {
  form: Form;
  references?: ReferenceCard[];
  kits?: BrandKit[];
  voices?: Voice[];
}) {
  const { control, register, watch } = form;
  const language = watch("language");
  const ready = (references ?? []).filter((r) => r.measured);
  return (
    <div className="flex flex-col gap-8">
      <Controller
        control={control}
        name="style_reference"
        render={({ field }) => (
          <fieldset className="flex flex-col gap-3">
            <legend className="mb-1 text-lead font-semibold">Un vídeo que te guste (opcional)</legend>
            <p className="text-caption text-text-muted">
              El estudio copia su ritmo, sus subtítulos y su línea gráfica, no su contenido. Se añaden en Biblioteca →
              Referencias.
            </p>
            <div role="radiogroup" aria-label="Estilo de referencia" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <Choice
                {...radioNav(["", ...ready.map((r) => r.ref_id)], field.value, field.onChange)("")}
                role="radio"
                aria-checked={!field.value}
                selected={!field.value}
                onClick={() => field.onChange("")}
              >
                <span className="pr-6 font-semibold">Que decida el estudio</span>
                <span className="text-caption text-text-muted">Sin referencia: el estilo sale del plan creativo y tu marca.</span>
              </Choice>
              {ready.map((r) => (
                <Choice
                  key={r.ref_id}
                  {...radioNav(["", ...ready.map((x) => x.ref_id)], field.value, field.onChange)(r.ref_id)}
                  role="radio"
                  aria-checked={field.value === r.ref_id}
                  selected={field.value === r.ref_id}
                  onClick={() => field.onChange(r.ref_id)}
                >
                  <span className="pr-6 font-semibold">{r.name}</span>
                  {r.summary && <span className="line-clamp-2 text-caption text-text-muted">{r.summary}</span>}
                  {r.palette.length > 0 && (
                    // Las muestras son el dato (colores medidos del vídeo), no estilo de la web
                    <span aria-hidden className="flex h-2 overflow-hidden rounded-sm">
                      {r.palette.map((c) => (
                        <span key={c} className="flex-1" style={{ background: c }} />
                      ))}
                    </span>
                  )}
                </Choice>
              ))}
            </div>
          </fieldset>
        )}
      />
      <div className="grid gap-6 md:grid-cols-2">
        <Controller
          control={control}
          name="brand"
          render={({ field }) => (
            <Field label="Marca" hint="Colores, tipografías y logo del grafismo.">
              {(a) => (
                <Select
                  {...a}
                  value={field.value || "default"}
                  onValueChange={(v) => field.onChange(v === "default" ? "" : v)}
                  options={[{ value: "default", label: "Sin kit propio" }, ...(kits ?? []).map((k) => ({ value: k.id, label: k.name }))]}
                />
              )}
            </Field>
          )}
        />
        <Controller
          control={control}
          name="voice_id"
          render={({ field }) => (
            <Field label="Voz" hint="Solo si el vídeo lleva voz en off. Las de su idioma.">
              {(a) => (
                <Select
                  {...a}
                  value={field.value || "none"}
                  onValueChange={(v) => field.onChange(v === "none" ? "" : v)}
                  options={[
                    { value: "none", label: "Que la elija el estudio" },
                    ...(voices ?? [])
                      .filter((x) => !x.error && x.language === language)
                      .map((x) => ({ value: x.id, label: `${x.display_name} (${x.accent})` })),
                  ]}
                />
              )}
            </Field>
          )}
        />
      </div>
      <Field label="Tono (opcional)" hint="Por ejemplo: cercano y con humor, serio y técnico, enérgico.">
        {(a) => <Input {...a} {...register("tone")} autoComplete="off" />}
      </Field>
    </div>
  );
}

/* ---------------------------------------------------------------- 4. Qué hacer y lanzar */
export function StepLaunch({
  form,
  resolveSession,
  summary,
}: {
  form: Form;
  resolveSession: boolean;
  summary: { label: string; value: string }[];
}) {
  const { control } = form;
  const keys = (Object.keys(TREATMENT_LABEL) as (keyof typeof TREATMENT_LABEL)[]).filter(
    (k) => k !== "resolve_session" || resolveSession,
  );
  return (
    <div className="flex flex-col gap-8">
      <Controller
        control={control}
        name="treatments"
        render={({ field }) => (
          <div className="flex flex-col gap-6">
            <fieldset className="flex flex-col gap-3">
              <legend className="mb-1 text-lead font-semibold">El montaje</legend>
              <div role="radiogroup" aria-label="El montaje" className="grid gap-3 md:grid-cols-3">
                {(Object.keys(EDIT_LABEL) as (keyof typeof EDIT_LABEL)[]).map((k, _i, all) => (
                  <Choice
                    key={k}
                    {...radioNav(all, field.value.edit, (edit) => field.onChange({ ...field.value, edit }))(k)}
                    role="radio"
                    aria-checked={field.value.edit === k}
                    selected={field.value.edit === k}
                    onClick={() => field.onChange({ ...field.value, edit: k })}
                  >
                    <span className="pr-6 font-semibold">{EDIT_LABEL[k]}</span>
                  </Choice>
                ))}
              </div>
            </fieldset>
            <fieldset className="flex flex-col gap-3">
              <legend className="mb-1 text-lead font-semibold">Lo que se hará seguro</legend>
              <p className="text-caption text-text-muted">Ya viene marcado según cómo empezaste. Lo que marques se hace siempre.</p>
              <ul className="grid gap-2 md:grid-cols-2">
                {keys.map((k) => (
                  <li key={k} className="flex items-start gap-3 rounded-lg border border-border bg-surface p-3">
                    <Checkbox
                      id={`t-${k}`}
                      checked={field.value[k]}
                      onCheckedChange={(on) => field.onChange({ ...field.value, [k]: on === true })}
                    />
                    <Label htmlFor={`t-${k}`} className="flex cursor-pointer flex-col gap-1 font-normal">
                      <span className="font-semibold">{TREATMENT_LABEL[k]}</span>
                      <span className="text-caption text-text-muted">{TREATMENT_HELP[k]}</span>
                    </Label>
                  </li>
                ))}
              </ul>
            </fieldset>
            <fieldset className="flex flex-col gap-3">
              <legend className="mb-1 text-lead font-semibold">Cuánto se transforma</legend>
              <div role="radiogroup" aria-label="Cuánto se transforma" className="grid grid-cols-3 gap-3">
                {(Object.keys(INTENSITY_LABEL) as (keyof typeof INTENSITY_LABEL)[]).map((k, _i, all) => (
                  <Choice
                    key={k}
                    {...radioNav(all, field.value.intensity, (intensity) => field.onChange({ ...field.value, intensity }))(k)}
                    role="radio"
                    aria-checked={field.value.intensity === k}
                    selected={field.value.intensity === k}
                    onClick={() => field.onChange({ ...field.value, intensity: k })}
                    className="items-center text-center"
                  >
                    <span className="font-semibold">{INTENSITY_LABEL[k]}</span>
                  </Choice>
                ))}
              </div>
            </fieldset>
          </div>
        )}
      />
      <section aria-labelledby="resumen-title" className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-4">
        <h2 id="resumen-title" className="text-section font-medium">
          Resumen
        </h2>
        <dl className="grid gap-3 sm:grid-cols-2">
          {summary.map((s) => (
            <div key={s.label}>
              <dt className="text-caption text-text-muted">{s.label}</dt>
              <dd>{s.value}</dd>
            </div>
          ))}
        </dl>
        <div className="flex flex-col gap-2">
          <p className="text-caption font-semibold uppercase tracking-wide text-text-muted">Qué pasará</p>
          <StepTimeline steps={CREATIVE_STEPS} current={-1} state="idle" label="Pasos de la producción" />
          <ol className="flex list-decimal flex-col gap-1 pl-5 text-caption text-text-muted">
            {CREATIVE_STEPS.map((s) => (
              <li key={s.key}>
                <span className="font-semibold text-text">{s.label}:</span> {s.hint}.
              </li>
            ))}
          </ol>
        </div>
      </section>
    </div>
  );
}

/** Lo que guía cada paso del asistente (columna lateral). */
export const STEP_GUIDE = [
  {
    decide: "Cómo empiezas (cada opción ya marca lo que hará el estudio) y con qué material.",
    next: "Tu material se ordena y se transcribe lo que se dice, para montar por frases.",
  },
  {
    decide: "De qué va el vídeo y dónde se publica. Con un par de frases basta.",
    next: "El estudio escribe un plan creativo (idea, gancho y estructura) que revisas antes de producir.",
  },
  {
    decide: "Si quieres parecerte a un vídeo que te gusta, tu marca y la voz. Todo es opcional.",
    next: "El plan y el grafismo siguen el ritmo y la línea gráfica de la referencia, dentro de tu marca.",
  },
  {
    decide: "Lo que se hará seguro y cuánto se transforma. Ya viene relleno: revisa y crea.",
    next: "Empieza la producción. Te avisamos en «Por revisar» cuando te toque decidir.",
  },
] as const;

export { Guide };
