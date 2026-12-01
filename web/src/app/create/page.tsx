"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, ArrowRight } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { AppShell } from "@/components/studio/app-shell";
import { PhoneMockup } from "@/components/studio/phone-mockup";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { StepTimeline } from "@/components/studio/step-timeline";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { briefVideo, emptyTreatments, INTENTS, isIntent, LANGUAGES, treatmentsSchema } from "@/lib/brief";
import { INTENSITY_LABEL, platformLabel, treatmentsSummary } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { Guide, STEP_GUIDE, StepIdea, StepLaunch, StepMaterial, StepStyle } from "./steps";

const schema = z
  .object({
    intent: z.enum(["polish", "remix", "idea"]),
    assets: z.array(z.string()),
    title: z.string().trim().min(1, "Ponle un título para reconocerlo"),
    topic: z.string().trim().min(1, "Cuenta en una frase de qué trata"),
    objective: z.string(),
    platforms: z.array(z.string()).min(1, "Elige al menos una red"),
    language: z.enum(["es", "en"]),
    style_reference: z.string(),
    brand: z.string(),
    voice_id: z.string(),
    tone: z.string(),
    treatments: treatmentsSchema,
  })
  .superRefine((v, ctx) => {
    if (INTENTS[v.intent].needsMaterial && !v.assets.length)
      ctx.addIssue({ code: "custom", path: ["assets"], message: "Elige al menos un vídeo o súbelo" });
  });
export type CreateValues = z.infer<typeof schema>;

const STEPS = [
  { label: "Material", hint: "Cómo empiezas y con qué" },
  { label: "Qué quieres", hint: "De qué trata y dónde se publica" },
  { label: "Estilo", hint: "Referencia, marca y voz" },
  { label: "Crear", hint: "Qué se hará y resumen" },
] as const;
/** Campos que se validan para pasar de cada paso. */
const STEP_FIELDS: (keyof CreateValues)[][] = [["intent", "assets"], ["title", "topic", "platforms", "language"], [], ["treatments"]];
const DRAFT_KEY = "studio.create.draft";

const defaults = (intent: CreateValues["intent"] = "remix"): CreateValues => ({
  intent,
  assets: [],
  title: "",
  topic: "",
  objective: "",
  platforms: ["instagram_reels"],
  language: "es",
  style_reference: "",
  brand: "",
  voice_id: "",
  tone: "",
  treatments: INTENTS[intent].treatments ?? emptyTreatments(),
});

function readDraft(): { step: number; values: CreateValues } | null {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    const d = JSON.parse(raw);
    const v = schema.safeParse(d.values); // un borrador de otra versión del formulario no se recupera a medias
    return v.success || (d.values && isIntent(d.values.intent)) ? { step: Number(d.step) || 0, values: { ...defaults(d.values.intent), ...d.values } } : null;
  } catch {
    return null;
  }
}
function saveDraft(step: number, values: CreateValues) {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ step, values }));
  } catch {
    /* sin almacenamiento: el asistente funciona igual, sin recordar */
  }
}
function clearDraft() {
  try {
    localStorage.removeItem(DRAFT_KEY);
  } catch {
    /* nada que borrar */
  }
}

/** useSearchParams (?intent=… desde Inicio, ?style=… desde una referencia) exige un límite de Suspense. */
export default function CreatePage() {
  return (
    <Suspense fallback={<AppShell><LoadingState rows={6} /></AppShell>}>
      <CreateView />
    </Suspense>
  );
}

function CreateView() {
  const router = useRouter();
  const search = useSearchParams();
  const fromUrl = search.get("intent");
  const styleFromUrl = search.get("style") ?? "";
  const [step, setStep] = useState(0);
  const [restored, setRestored] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [uploaded, setUploaded] = useState<string[]>([]);

  const assets = useApi(() => api.assets("bronze/", "", true), [uploaded.length], { key: `assets:previews:${uploaded.length}` });
  const platforms = useApi(api.platforms, [], { key: "platforms", refetchOnFocus: false });
  const references = useApi(api.references, [], { key: "references", refetchOnFocus: false });
  const kits = useApi(api.brandKits, [], { key: "brand-kits", refetchOnFocus: false });
  const voices = useApi(api.voices, [], { key: "voices", refetchOnFocus: false });
  const services = useApi(api.services, [], { key: "services", refetchOnFocus: false });
  const resolveSession = services.data?.services.some((s) => s.id === "resolve" && s.session) ?? false;

  const form = useForm<CreateValues>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: { ...defaults(isIntent(fromUrl) ? fromUrl : "remix"), style_reference: styleFromUrl },
  });
  const { watch, trigger, handleSubmit, reset, setValue, formState } = form;
  const values = watch();

  // Borrador: si se entra sin atajo ni referencia en la URL, se recupera donde se dejó
  useEffect(() => {
    if (fromUrl || styleFromUrl) return;
    const d = readDraft();
    if (d) {
      reset(d.values);
      setStep(Math.min(d.step, STEPS.length - 1));
      setRestored(true);
    }
  }, [fromUrl, styleFromUrl, reset]);
  // El borrador se guarda mientras se rellena; tras crear el vídeo ya no (si no, volvería en la próxima visita)
  const created = useRef(false);
  useEffect(() => {
    if (!created.current) saveDraft(step, values);
  }, [step, values]);

  // Cambiar cómo se empieza rellena de nuevo lo que hará el estudio (también al volver al de partida)
  const intent = values.intent;
  const prevIntent = useRef(intent);
  useEffect(() => {
    if (prevIntent.current !== intent) {
      prevIntent.current = intent;
      setValue("treatments", INTENTS[intent].treatments, { shouldValidate: true });
    }
  }, [intent, setValue]);

  // Al cambiar de paso, el foco va al título del paso (el lector de pantalla anuncia dónde está)
  const heading = useRef<HTMLHeadingElement>(null);
  const firstRender = useRef(true);
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    heading.current?.focus();
  }, [step]);

  const spec = useApi(() => api.mockupSpec(values.platforms[0] ?? "instagram_reels"), [values.platforms[0]], {
    key: `mockup:${values.platforms[0] ?? "instagram_reels"}`,
    refetchOnFocus: false,
  });
  const base = useMemo(
    () => (assets.data ?? []).find((a) => a.path === values.assets[0] && (a.kind === "video" || a.kind === "image")),
    [assets.data, values.assets],
  );

  const next = async () => {
    if (await trigger(STEP_FIELDS[step])) setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };
  const back = () => setStep((s) => Math.max(0, s - 1));
  const startOver = () => {
    clearDraft();
    reset(defaults());
    prevIntent.current = defaults().intent;
    setStep(0);
    setRestored(false);
  };

  const onSubmit = handleSubmit(
    async (v) => {
    setFailure(undefined);
    try {
      const kinds = Object.fromEntries((assets.data ?? []).map((a) => [a.path, a.kind]));
      const video = briefVideo({ ...v, notes: "" }, kinds);
      const { campaign_id } = await api.submit({
        title: v.title.trim(),
        objective: v.objective.trim() || v.topic.trim(),
        audience: "",
        brand: v.brand || "default",
        voice_id: v.voice_id,
        style_reference: v.style_reference,
        tone: v.tone.trim(),
        deadline: null,
        constraints: [],
        require_human_gates: true,
        platforms: v.platforms,
        videos: [video],
      });
      created.current = true;
      clearDraft();
      router.push(`/campaigns/${encodeURIComponent(campaign_id)}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // lo rellenado se conserva
    }
    },
    // Algo de un paso anterior no vale (p. ej. un borrador antiguo): se vuelve a ese paso para verlo
    (errors) => {
      const bad = STEP_FIELDS.findIndex((fields) => fields.some((f) => f in errors));
      if (bad >= 0) setStep(bad);
    },
  );

  const ref = (references.data ?? []).find((r) => r.ref_id === values.style_reference);
  const summary = [
    { label: "Cómo empiezas", value: INTENTS[values.intent].title },
    { label: "Material", value: values.assets.length ? `${values.assets.length} ${values.assets.length === 1 ? "fichero" : "ficheros"}` : "Ninguno" },
    { label: "Dónde se publica", value: values.platforms.map(platformLabel).join(", ") || "—" },
    { label: "Idioma", value: LANGUAGES.find((l) => l.value === values.language)?.label ?? values.language },
    { label: "Estilo", value: ref ? ref.name : "Lo decide el estudio" },
    {
      label: "Lo que se hará",
      value: `${treatmentsSummary(values.treatments).join(", ") || "Lo decide el estudio"} · ${INTENSITY_LABEL[values.treatments.intensity]}`,
    },
  ];
  const last = step === STEPS.length - 1;

  return (
    <AppShell>
      <header className="flex flex-col gap-4">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <div className="flex flex-col gap-1">
            <p className="text-caption font-semibold uppercase tracking-wide text-text-muted">
              Crear vídeo · paso {step + 1} de {STEPS.length}
            </p>
            <h1 ref={heading} tabIndex={-1} className="text-title font-medium outline-none">
              {STEPS[step].label}
            </h1>
          </div>
          <p className="text-caption text-text-muted">
            {restored && (
              <>
                Has vuelto a tu borrador.{" "}
                <button type="button" onClick={startOver} className="cursor-pointer text-primary hover:underline">
                  Empezar de nuevo
                </button>
                {" · "}
              </>
            )}
            <Link href="/campaigns/new" className="text-primary hover:underline">
              Campaña con varios vídeos
            </Link>
          </p>
        </div>
        <StepTimeline steps={STEPS} current={step} label={`Crear vídeo: ${STEPS[step].label}`} />
      </header>

      <form
        // Antes del último paso, Enter en un campo avanza en vez de crear el vídeo: el formulario ya es válido en
        // el paso 2 (redes y tratamientos vienen por defecto) y se crearía sin ver el estilo ni el resumen
        onSubmit={(e) => {
          if (!last) {
            e.preventDefault();
            void next();
            return;
          }
          void onSubmit(e);
        }}
        noValidate
        className="grid gap-8 lg:grid-cols-[var(--layout-mockup)_minmax(0,1fr)]"
      >
        {/* El lienzo: el material elegido en el formato de la primera red, con lo que tapa su interfaz */}
        <div className="hidden lg:block">
          <div className="sticky top-8 flex flex-col gap-3">
            {spec.data ? (
              <PhoneMockup spec={spec.data} base={base} emptyText="Aquí verás tu material en el formato de la red" />
            ) : (
              <LoadingState rows={1} className="aspect-[9/16]" />
            )}
          </div>
        </div>

        <div className="flex min-w-0 flex-col gap-8">
          <Guide decide={STEP_GUIDE[step].decide} next={STEP_GUIDE[step].next} />
          {step === 0 && <StepMaterial form={form} assets={assets} onUploaded={(p) => setUploaded((u) => [...u, ...p])} />}
          {step === 1 && <StepIdea form={form} platforms={platforms.data} />}
          {step === 2 && <StepStyle form={form} references={references.data} kits={kits.data} voices={voices.data} />}
          {step === 3 && <StepLaunch form={form} resolveSession={resolveSession} summary={summary} />}

          {failure && <ErrorState title="No se pudo crear el vídeo" message={failure} />}
          <div className="sticky bottom-0 flex items-center justify-between gap-3 border-t border-border bg-surface-muted py-4">
            <Button type="button" variant="secondary" onClick={back} disabled={step === 0}>
              <ArrowLeft aria-hidden className="size-4" />
              Atrás
            </Button>
            {/* Claves distintas: React crea un botón nuevo en vez de convertir «Siguiente» en «Crear vídeo» dentro del
                mismo clic (el navegador terminaría ese clic enviando el formulario y crearía el vídeo sin querer) */}
            {last ? (
              <Button key="crear" type="submit" disabled={formState.isSubmitting}>
                {formState.isSubmitting ? "Creando…" : "Crear vídeo"}
              </Button>
            ) : (
              <Button key="siguiente" type="button" onClick={next}>
                Siguiente: {STEPS[step + 1].label}
                <ArrowRight aria-hidden className="size-4" />
              </Button>
            )}
          </div>
        </div>
      </form>
    </AppShell>
  );
}
