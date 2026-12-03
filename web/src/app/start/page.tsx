"use client";
import Link from "next/link";
import { AppShell, CREATE_HREF } from "@/components/studio/app-shell";
import { PageHeader, Section } from "@/components/studio/page-header";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { UploadMaterialDialog } from "@/components/studio/upload-material-dialog";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { HealthCheck, HealthStatus, TaskStatus } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** Mismos tonos y etiquetas que Salud: es el mismo diagnóstico, contado como pasos. */
const TONE: Record<HealthStatus, TaskStatus> = {
  ok: "done",
  warn: "awaiting_approval",
  fail: "failed",
  skip: "pending",
};
const LABEL: Record<HealthStatus, string> = {
  ok: "Bien",
  warn: "Aviso",
  fail: "Fallo",
  skip: "Sin comprobar",
};
const SEVERITY: Record<HealthStatus, number> = {
  fail: 2,
  warn: 1,
  ok: 0,
  skip: 0,
};

type Row = {
  id: string;
  title: string;
  status: HealthStatus;
  hint: string;
  action?: React.ReactNode;
};

function worst(...s: HealthStatus[]): HealthStatus {
  return s.reduce((a, b) => (SEVERITY[b] > SEVERITY[a] ? b : a), "ok");
}

function RowList({ rows, label }: { rows: Row[]; label: string }) {
  return (
    <ul aria-label={label} className="flex flex-col divide-y divide-border rounded-lg border border-border bg-surface">
      {rows.map((r) => (
        <li key={r.id} className="flex flex-col gap-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">{r.title}</span>
            <StatusBadge status={TONE[r.status]}>{LABEL[r.status]}</StatusBadge>
          </div>
          {r.hint && <p className="text-text-muted">{r.hint}</p>}
          {r.action && <div className="flex flex-wrap gap-2">{r.action}</div>}
        </li>
      ))}
    </ul>
  );
}

/** Pista del worker de una cola de la GPU: la misma cuenta de workers vivos que usa Salud. */
function workerHint(c: HealthCheck | undefined, what: string): string {
  if (!c) return "Aún sin comprobar.";
  if (c.detail.live_workers === 0)
    return "No hay ningún worker de GPU conectado: los jobs esperan en cola. En local, make kind-up arranca la GPU.";
  return c.status === "ok" ? `Hay GPU escuchando la cola de ${what}.` : c.hint;
}

/** Fila de una capacidad de la GPU: el estado es el peor de sus dos factores y la pista explica los que fallan. */
function gpuRow(
  id: string,
  title: string,
  worker: HealthCheck | undefined,
  what: string,
  resource: { status: HealthStatus; hint: string },
): Row {
  const w: HealthStatus = worker?.status ?? "skip";
  const hints = [
    resource.status !== "ok" ? resource.hint : "",
    w !== "ok" || resource.status === "ok" ? workerHint(worker, what) : "",
  ];
  return { id, title, status: worst(w, resource.status), hint: hints.filter(Boolean).join(" ") };
}

export default function StartPage() {
  const health = useApi(api.health, [], { key: "ops:health", refetchOnFocus: false });
  const templates = useApi(api.templates, [], { key: "templates", refetchOnFocus: false });
  const voices = useApi(api.voices, [], { key: "voices", refetchOnFocus: false });
  const assets = useApi(() => api.assets("bronze/"), [], { key: "assets", refetchOnFocus: false });

  const check = (id: string): HealthCheck | undefined => health.data?.checks.find((c) => c.id === id);
  const status = (id: string): HealthStatus => check(id)?.status ?? "skip";
  const families = new Set(Object.values(templates.data?.generation ?? {}).map((t) => t.family));
  const voiceCount = (voices.data ?? []).filter((v) => !v.error).length;
  const videoCount = (assets.data ?? []).filter((a) => a.kind === "video").length;

  const platformRows: Row[] = [
    {
      id: "llm",
      title: "Modelo de lenguaje (IA de los agentes)",
      status: worst(status("llm.config"), status("llm.auth")),
      hint:
        status("llm.auth") === "ok"
          ? "Los agentes pueden planificar y producir campañas."
          : (check("llm.auth")?.hint ?? check("llm.config")?.hint ?? "Sin una clave válida ninguna campaña avanza."),
    },
    {
      id: "finishing",
      title: "Montaje, color, sonido y master",
      status: status("workers.studio-media"),
      hint:
        status("workers.studio-media") === "ok"
          ? "Lo hace la propia plataforma, sin programas de edición."
          : "Falta el worker de acabado: el detalle está en Salud.",
    },
    gpuRow("image", "Generar imágenes", check("workers.comfy-image"), "imagen", {
      status: templates.error ? "skip" : families.has("image") ? "ok" : "warn",
      hint: templates.error
        ? "No se pudieron leer las plantillas."
        : "No hay plantillas de imagen aprobadas: las añade el equipo técnico.",
    }),
    gpuRow("video", "Generar vídeo con IA", check("workers.comfy-video"), "vídeo", {
      status: templates.error ? "skip" : families.has("video") ? "ok" : "warn",
      hint: templates.error
        ? "No se pudieron leer las plantillas."
        : "No hay plantillas de vídeo aprobadas: las añade el equipo técnico.",
    }),
    {
      ...gpuRow("voice", "Voz en off", check("workers.comfy-voice"), "voz", {
        status: voices.error ? "skip" : voiceCount ? "ok" : "warn",
        hint: voices.error
          ? "No se pudo leer la biblioteca de voces."
          : "Aún no hay voces en la biblioteca: da de alta una en Voces.",
      }),
      action:
        !voiceCount && !voices.error ? (
          <Button asChild variant="secondary" size="sm">
            <Link href="/voices">Ver voces</Link>
          </Button>
        ) : undefined,
    },
  ];

  const loading = [health, assets, templates, voices].some((x) => x.loading && !x.data && !x.error);
  return (
    <AppShell>
      <PageHeader
        title="Primeros pasos"
        description="De tus vídeos a piezas listas para publicar. Lo más habitual: subes tus vídeos y una campaña los rehace con IA (cortes, subtítulos, gráficos, voz, planos generados) según lo que marques."
      />
      {loading ? (
        <LoadingState rows={5} />
      ) : (
        <>
          <Section
            id="platform"
            title="1 · Lo que necesita la plataforma"
            description="Estado real de esta instalación. El detalle de cada comprobación está en Salud."
            action={
              <Link href="/health" className="text-primary hover:underline">
                Ver Salud
              </Link>
            }
          >
            {health.error && !health.data ? (
              <ErrorState title="No se pudo obtener el diagnóstico" message={health.error.message} onRetry={health.retry} />
            ) : (
              <RowList rows={platformRows} label="Lo que necesita la plataforma" />
            )}
          </Section>

          <Section id="material" title="2 · Sube tus vídeos" description="Vídeo, foto o audio, desde el móvil o el ordenador.">
            {assets.error && !assets.data ? (
              <ErrorState title="No se pudo leer el material" message={assets.error.message} onRetry={assets.retry} />
            ) : (
              <RowList
                label="Tu material"
                rows={[
                  {
                    id: "material",
                    title: videoCount
                      ? `${videoCount} ${videoCount === 1 ? "vídeo subido" : "vídeos subidos"}`
                      : "Aún no hay vídeos",
                    status: videoCount ? "ok" : "warn",
                    hint: "Se guardan tal cual en bronze (nunca se modifican). Cada campaña trabaja sobre copias.",
                    action: (
                      <>
                        <UploadMaterialDialog size="sm" variant="secondary" onUploaded={() => void assets.retry()} />
                        <Button asChild variant="secondary" size="sm">
                          <Link href="/material">Ver material</Link>
                        </Button>
                      </>
                    ),
                  },
                ]}
              />
            )}
          </Section>

          <Section
            id="campaign"
            title="3 · Rehaz tus vídeos"
            description="El camino principal: una campaña con agentes que trabajan sobre tu material."
          >
            <RowList
              label="Rehacer tus vídeos"
              rows={[
                {
                  id: "campaign",
                  title: "Crear vídeo",
                  status: status("llm.auth") === "ok" && videoCount ? "ok" : "warn",
                  hint: "Por cada vídeo eliges el material y qué hacer con él: montaje nuevo o mantener el tuyo, subtítulos, gráficos y animaciones, voz en off, planos generados con IA, portada, color y sonido, y la intensidad. Lo que marques se hace seguro; tú apruebas el plan, el montaje y la versión final en «Por revisar».",
                  action: (
                    <Button asChild size="sm">
                      <Link href={CREATE_HREF}>Crear vídeo</Link>
                    </Button>
                  ),
                },
              ]}
            />
          </Section>

          <Section
            id="pieces"
            title="4 · Prueba piezas sueltas"
            description="Sin agentes: generas a mano y comparas variantes. Lo que valga se promueve a una campaña."
          >
            <RowList
              label="Piezas sueltas"
              rows={[
                {
                  id: "playground",
                  title: "Playground: imagen, vídeo y voz",
                  status: worst(status("workers.comfy-image"), status("workers.comfy-video"), status("workers.comfy-voice")),
                  hint: "Imagen desde texto, vídeo desde una imagen (por ejemplo, un fotograma de tu material) o desde texto, y voz con una voz de la biblioteca. «Usar como entrada» encadena una imagen generada con un vídeo.",
                  action: (
                    <Button asChild variant="secondary" size="sm">
                      <Link href="/playground">Ver Playground</Link>
                    </Button>
                  ),
                },
              ]}
            />
          </Section>
        </>
      )}
    </AppShell>
  );
}
