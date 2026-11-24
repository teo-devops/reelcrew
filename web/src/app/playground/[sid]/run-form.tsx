"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { FlaskConical } from "lucide-react";
import { useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input, Label, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import type { GenerationTemplate, PlaygroundRunRequest, TemplateParam, VoiceFunction } from "@/lib/types";
import { VOICE_FUNCTIONS } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** Igual que sessions.MAX_VARIANTS en el backend. */
const MAX_VARIANTS = 8;
const AUTO = "auto";
const NONE = "none";
const FUNCTION_LABEL: Record<VoiceFunction, string> = { hook: "Hook (gancho)", desarrollo: "Desarrollo", cierre: "Cierre / CTA" };
const LONG_TEXT = new Set(["prompt", "negative", "negative_prompt"]);

/** "42, 7" -> [42, 7]; null si alguna no es un entero ≥ 0. */
function parseSeeds(text: string): number[] | null {
  const vals = text.split(",").map((s) => s.trim()).filter(Boolean);
  if (!vals.length || vals.some((v) => !/^\d+$/.test(v))) return null;
  return [...new Set(vals.map(Number))];
}

const seedsField = z
  .string()
  .refine((s) => parseSeeds(s) !== null, "Enteros separados por comas, p. ej. 42, 7")
  .refine((s) => (parseSeeds(s)?.length ?? 0) <= MAX_VARIANTS, `Máximo ${MAX_VARIANTS} variantes por run`);

const isNumeric = (p: TemplateParam) => p.type === "integer" || p.type === "number" || p.type === "float";

/** Esquema zod de los parámetros de una plantilla: todo se edita como texto y se convierte al enviar. */
function schemaFor(t: GenerationTemplate) {
  const shape: Record<string, z.ZodString> = {};
  for (const [k, p] of Object.entries(t.params)) {
    if (k === "seed") continue; // las semillas van aparte: una variante por semilla
    let f = z.string();
    if (p.required) f = f.trim().min(1, "Obligatorio");
    shape[k] = isNumeric(p) ? f.refine((s) => s.trim() === "" || Number.isFinite(Number(s)), "Tiene que ser un número") : f;
  }
  return z.object({
    params: z.object(shape),
    seeds: seedsField,
    brand: z.string(),
    provider: z.string(),
    confirm_paid: z.boolean(),
    note: z.string(),
  });
}

/** Selector de proveedor de una capacidad: automático (GPU propia, regla 9) o uno disponible elegido a mano. */
function useProviders(capability: string) {
  const caps = useApi(api.capabilities, [], { key: "capabilities", refetchOnFocus: false });
  const providers = caps.data?.[capability]?.providers ?? {};
  const options = [
    { value: AUTO, label: "Automático (GPU propia)" },
    ...Object.entries(providers).map(([id, p]) => ({
      value: id,
      label: `${id}${p.paid ? " · de pago" : ""}${p.available ? "" : " · no disponible"}`,
      disabled: !p.available,
    })),
  ];
  return { options, isPaid: (id: string) => Boolean(providers[id]?.paid) };
}

function PaidConfirm({ checked, onChange, provider }: { checked: boolean; onChange: (v: boolean) => void; provider: string }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-start gap-3">
        <Checkbox id="confirm-paid" checked={checked} onCheckedChange={(on) => onChange(on === true)} aria-invalid={!checked} />
        <Label htmlFor="confirm-paid" className="font-normal">
          {provider} factura por uso. Confirmo el gasto de estas variantes.
        </Label>
      </div>
      {!checked && (
        <p role="alert" className="text-caption text-danger">
          Confírmalo o vuelve a «Automático».
        </p>
      )}
    </div>
  );
}

function TemplateForm({
  name,
  template,
  onLaunch,
}: {
  name: string;
  template: GenerationTemplate;
  onLaunch: (body: PlaygroundRunRequest) => Promise<void>;
}) {
  const who = useWho();
  const [failure, setFailure] = useState<string>();
  const kits = useApi(api.brandKits, [], { key: "brand-kits", refetchOnFocus: false });
  const providers = useProviders(`gen.${template.family}`);
  const schema = useMemo(() => schemaFor(template), [template]);
  type Values = z.infer<typeof schema>;
  const entries = Object.entries(template.params).filter(([k]) => k !== "seed");
  const { register, control, handleSubmit, watch, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: {
      params: Object.fromEntries(entries.map(([k, p]) => [k, p.default == null ? "" : String(p.default)])),
      seeds: String(template.params.seed?.default ?? 42),
      brand: NONE,
      provider: AUTO,
      confirm_paid: false,
      note: "",
    },
  });
  const err = formState.errors;
  const provider = watch("provider");
  const paid = provider !== AUTO && providers.isPaid(provider);
  const confirmed = watch("confirm_paid");
  const seedCount = parseSeeds(watch("seeds"))?.length ?? 0;

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) return setFailure("Indica tu nombre: tu playground es la rama playground-<tu nombre>");
    setFailure(undefined);
    const params: Record<string, unknown> = {};
    const inputs: Record<string, string> = {};
    for (const [k, p] of entries) {
      const raw = (v.params as Record<string, string>)[k]?.trim() ?? "";
      if (!raw) continue;
      if (p.type === "input") inputs[k] = raw;
      else params[k] = isNumeric(p) ? Number(raw) : raw;
    }
    try {
      await onLaunch({
        kind: "template",
        template: name,
        params,
        input_assets: inputs,
        seeds: parseSeeds(v.seeds) ?? [42],
        provider: v.provider === AUTO ? null : v.provider,
        confirm_paid: v.confirm_paid,
        brand: v.brand === NONE ? "" : v.brand,
        note: v.note.trim(),
      });
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // el formulario conserva los datos
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
      {template.description && <p className="text-text-muted">{template.description}</p>}
      <div className="grid gap-6 md:grid-cols-2">
        {entries.map(([k, p]) => {
          const label = p.required ? k : `${k} (opcional)`;
          const hint =
            p.type === "input"
              ? "Ruta del lago (silver/… o bronze/…) del fichero de entrada."
              : (p.description ?? (p.default != null ? `Por defecto ${String(p.default)}.` : undefined));
          const error = (err.params as Record<string, { message?: string }> | undefined)?.[k]?.message;
          return (
            <Field key={k} label={label} hint={hint} error={error} className={LONG_TEXT.has(k) ? "md:col-span-2" : undefined}>
              {(a) =>
                LONG_TEXT.has(k) ? (
                  <Textarea {...a} {...register(`params.${k}` as const)} rows={3} />
                ) : (
                  <Input
                    {...a}
                    {...register(`params.${k}` as const)}
                    inputMode={isNumeric(p) ? "decimal" : undefined}
                    className={p.type === "input" || isNumeric(p) ? "font-mono" : undefined}
                    autoComplete="off"
                  />
                )
              }
            </Field>
          );
        })}
        <Field label="Semillas" hint={`Una variante por semilla (máx. ${MAX_VARIANTS}).`} error={err.seeds?.message}>
          {(a) => <Input {...a} {...register("seeds")} className="font-mono" autoComplete="off" />}
        </Field>
        <Controller
          control={control}
          name="brand"
          render={({ field }) => (
            <Field label="Estilo de marca" hint="Añade el prefijo y los negativos de generación del kit.">
              {(a) => (
                <Select
                  {...a}
                  value={field.value}
                  onValueChange={field.onChange}
                  options={[
                    { value: NONE, label: "Sin marca" },
                    ...(kits.data ?? []).map((k) => ({ value: `${k.id}@${k.version}`, label: `${k.name} · v${k.version}` })),
                  ]}
                />
              )}
            </Field>
          )}
        />
        <Controller
          control={control}
          name="provider"
          render={({ field }) => (
            <Field label="Proveedor" hint="Por defecto se genera en la GPU propia.">
              {(a) => <Select {...a} value={field.value} onValueChange={field.onChange} options={providers.options} />}
            </Field>
          )}
        />
        <Field label="Nota (opcional)">{(a) => <Input {...a} {...register("note")} autoComplete="off" />}</Field>
      </div>
      {paid && (
        <Controller
          control={control}
          name="confirm_paid"
          render={({ field }) => <PaidConfirm checked={field.value} onChange={field.onChange} provider={provider} />}
        />
      )}
      <WhoField who={who} />
      {failure && <ErrorState title="No se pudo lanzar el run" message={failure} />}
      <div className="flex flex-wrap items-center gap-4">
        <Button
          type="submit"
          disabled={!formState.isValid || formState.isSubmitting || (paid && !confirmed)}
          aria-describedby={!formState.isValid ? "run-submit-hint" : undefined}
        >
          <FlaskConical className="size-4" aria-hidden />
          {formState.isSubmitting ? "Lanzando…" : seedCount === 1 ? "Lanzar 1 variante" : `Lanzar ${seedCount || ""} variantes`}
        </Button>
        {!formState.isValid && (
          <p id="run-submit-hint" className="text-caption text-text-muted">
            Completa los campos marcados para lanzar.
          </p>
        )}
      </div>
    </form>
  );
}

function TemplateTab({ family, onLaunch }: { family: "image" | "video"; onLaunch: (b: PlaygroundRunRequest) => Promise<void> }) {
  const { data, error, loading, retry } = useApi(api.templates, [], { key: "templates", refetchOnFocus: false });
  const list = Object.entries(data?.generation ?? {}).filter(([, t]) => t.family === family);
  const [chosen, setChosen] = useState<string>();
  const name = chosen ?? list[0]?.[0];
  if (loading && !data) return <LoadingState rows={2} />;
  if (error && !data) return <ErrorState title="No se pudieron leer las plantillas" message={error.message} onRetry={retry} />;
  if (!list.length || !name)
    return <EmptyState message={`No hay plantillas aprobadas de ${family === "image" ? "imagen" : "vídeo"}. Se dan de alta en Plantillas.`} />;
  return (
    <div className="flex flex-col gap-6">
      <Field label="Plantilla aprobada" hint="Solo se exponen los parámetros que el equipo aprobó.">
        {(a) => <Select {...a} value={name} onValueChange={setChosen} options={list.map(([n]) => ({ value: n, label: n }))} />}
      </Field>
      {/* key: cada plantilla tiene su propio formulario y esquema */}
      <TemplateForm key={name} name={name} template={data!.generation[name]} onLaunch={onLaunch} />
    </div>
  );
}

const voiceSchema = z.object({
  voice_id: z.string().min(1, "Elige una voz"),
  text: z.string().trim().min(1, "Escribe el texto"),
  function: z.string(),
  seeds: seedsField,
  provider: z.string(),
  confirm_paid: z.boolean(),
  note: z.string(),
});
type VoiceValues = z.infer<typeof voiceSchema>;

function VoiceTab({ onLaunch }: { onLaunch: (b: PlaygroundRunRequest) => Promise<void> }) {
  const who = useWho();
  const [failure, setFailure] = useState<string>();
  const voices = useApi(api.voices, [], { key: "voices", refetchOnFocus: false });
  const providers = useProviders("gen.voice");
  const { register, control, handleSubmit, watch, formState } = useForm<VoiceValues>({
    resolver: zodResolver(voiceSchema),
    mode: "onChange",
    defaultValues: { voice_id: "", text: "", function: "desarrollo", seeds: "4242", provider: AUTO, confirm_paid: false, note: "" },
  });
  const err = formState.errors;
  const provider = watch("provider");
  const paid = provider !== AUTO && providers.isPaid(provider);
  const confirmed = watch("confirm_paid");
  const usable = (voices.data ?? []).filter((v) => !v.error);

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) return setFailure("Indica tu nombre: tu playground es la rama playground-<tu nombre>");
    setFailure(undefined);
    try {
      await onLaunch({
        kind: "voice",
        voice_id: v.voice_id,
        function: v.function,
        params: { text: v.text.trim() },
        seeds: parseSeeds(v.seeds) ?? [4242],
        provider: v.provider === AUTO ? null : v.provider,
        confirm_paid: v.confirm_paid,
        note: v.note.trim(),
      });
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
      <p className="text-text-muted">
        Para afinar una voz (rejilla de parámetros, QA medido, presets) usa su laboratorio en Voces. Aquí pruebas un texto
        con su preset para combinarlo con imagen o vídeo.
      </p>
      {voices.error && !voices.data && (
        <ErrorState title="No se pudo leer la biblioteca de voces" message={voices.error.message} onRetry={voices.retry} />
      )}
      <div className="grid gap-6 md:grid-cols-2">
        <Controller
          control={control}
          name="voice_id"
          render={({ field }) => (
            <Field label="Voz" error={err.voice_id?.message}>
              {(a) => (
                <Select
                  {...a}
                  value={field.value}
                  onValueChange={field.onChange}
                  placeholder={voices.loading ? "Cargando voces…" : "Elige una voz"}
                  options={usable.map((v) => ({ value: v.id, label: `${v.display_name} · v${v.version}` }))}
                />
              )}
            </Field>
          )}
        />
        <Controller
          control={control}
          name="function"
          render={({ field }) => (
            <Field label="Función del bloque" hint="Usa el preset de la voz para esa función.">
              {(a) => (
                <Select
                  {...a}
                  value={field.value}
                  onValueChange={field.onChange}
                  options={VOICE_FUNCTIONS.map((f) => ({ value: f, label: FUNCTION_LABEL[f] }))}
                />
              )}
            </Field>
          )}
        />
        <Field label="Texto" hint="Se aplican el léxico y la normalización de la voz." error={err.text?.message} className="md:col-span-2">
          {(a) => <Textarea {...a} {...register("text")} rows={3} />}
        </Field>
        <Field label="Semillas" hint={`Una variante por semilla (máx. ${MAX_VARIANTS}).`} error={err.seeds?.message}>
          {(a) => <Input {...a} {...register("seeds")} className="font-mono" autoComplete="off" />}
        </Field>
        <Controller
          control={control}
          name="provider"
          render={({ field }) => (
            <Field label="Proveedor" hint="Por defecto se genera en la GPU propia.">
              {(a) => <Select {...a} value={field.value} onValueChange={field.onChange} options={providers.options} />}
            </Field>
          )}
        />
      </div>
      {paid && (
        <Controller
          control={control}
          name="confirm_paid"
          render={({ field }) => <PaidConfirm checked={field.value} onChange={field.onChange} provider={provider} />}
        />
      )}
      <WhoField who={who} />
      {failure && <ErrorState title="No se pudo lanzar el run" message={failure} />}
      <div className="flex flex-wrap items-center gap-4">
        <Button
          type="submit"
          disabled={!formState.isValid || formState.isSubmitting || (paid && !confirmed)}
          aria-describedby={!formState.isValid ? "voice-submit-hint" : undefined}
        >
          <FlaskConical className="size-4" aria-hidden />
          {formState.isSubmitting ? "Lanzando…" : "Lanzar"}
        </Button>
        {!formState.isValid && (
          <p id="voice-submit-hint" className="text-caption text-text-muted">
            Elige una voz y escribe el texto para lanzar.
          </p>
        )}
      </div>
    </form>
  );
}

/** Formulario de un run nuevo: una pestaña por capacidad. */
export function RunForm({ onLaunch }: { onLaunch: (b: PlaygroundRunRequest) => Promise<void> }) {
  return (
    <Tabs defaultValue="image">
      <TabsList aria-label="Capacidad">
        <TabsTrigger value="image">Imagen</TabsTrigger>
        <TabsTrigger value="video">Vídeo</TabsTrigger>
        <TabsTrigger value="voice">Voz</TabsTrigger>
      </TabsList>
      <TabsContent value="image">
        <TemplateTab family="image" onLaunch={onLaunch} />
      </TabsContent>
      <TabsContent value="video">
        <TemplateTab family="video" onLaunch={onLaunch} />
      </TabsContent>
      <TabsContent value="voice">
        <VoiceTab onLaunch={onLaunch} />
      </TabsContent>
    </Tabs>
  );
}
