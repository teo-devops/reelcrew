/** Textos y formatos de la interfaz (español). */
import type { DeliverableSpec, GateKind, TaskStatus, VideoTreatments } from "./types";

export const STATUS_LABEL: Record<TaskStatus, string> = {
  pending: "Pendiente",
  running: "En curso",
  awaiting_approval: "Esperando revisión",
  done: "Hecho",
  failed: "Fallido",
  rejected: "Rechazado",
  skipped: "Saltada",
};

const STAGE_LABEL: Record<string, string> = {
  init: "Iniciando",
  branch: "Preparando",
  silver: "Preparando material",
  creative_plan: "Plan creativo",
  production_plan: "Plan de producción",
  producing: "En producción",
  final_review: "Revisión final",
  promote_gold: "Entregando",
  done: "Terminada",
  completed: "Terminada",
  running: "En marcha",
  canceled: "Cancelada",
  terminated: "Detenida",
  timed_out: "Caducada",
  rejected: "Rechazada",
  failed: "Fallida",
  qa_passed: "QA superado",
  qa_failed: "QA fallido",
  packaging: "Preparando la publicación",
  resolve_session: "Sesión en Resolve",
  cancelled: "Cancelada",
  budget: "Presupuesto agotado",
};

export function stageLabel(stage: string | null | undefined): string {
  if (!stage) return "—";
  if (stage.startsWith("qa#")) return `Control de calidad (ronda ${Number(stage.slice(3)) + 1})`;
  return STAGE_LABEL[stage] ?? stage;
}

export const GATE_KIND_LABEL: Record<GateKind, string> = {
  "creative-plan": "Plan creativo",
  task: "Pieza para revisar",
  "final-review": "Revisión final",
  "task-failed": "Algo falló",
  budget: "Presupuesto agotado",
  "resolve-session": "Sesión en Resolve",
};

export const PLATFORM_LABEL: Record<string, string> = {
  tiktok: "TikTok",
  instagram_reels: "Instagram Reels",
  instagram_reels_1080: "Instagram Reels · 1080p ligera",
  youtube_shorts: "YouTube Shorts",
  youtube: "YouTube",
  linkedin: "LinkedIn",
};
export const platformLabel = (p: string) => PLATFORM_LABEL[p] ?? p;

export function usd(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return v.toLocaleString("es-ES", { style: "currency", currency: "USD", minimumFractionDigits: 2 });
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("es-ES", { dateStyle: "medium", timeStyle: "short" });
}

/** Nombre de un entregable, igual en todas las páginas: «Plataforma · formato · duración s». */
export function deliverableLabel(d: { platform: string; aspect: string; duration_s: number }): string {
  return `${platformLabel(d.platform)} · ${d.aspect} · ${d.duration_s} s`;
}

/** Número de revisión de un gate («…:edit:1» o «…:creative-plan:r1» → «r1»). */
export function revisionLabel(gateId: string): string {
  return `r${(gateId.split(":").pop() ?? "").replace(/^r/, "")}`;
}

/** URL del proyecto de Kitsu a partir de la URL de una tarea suya («…/productions/<id>/…»). */
export function kitsuProjectUrl(taskUrls: string[]): string {
  for (const u of taskUrls) {
    const m = u.match(/^(.*\/productions\/[^/]+)/);
    if (m) return m[1];
  }
  return "";
}

/** Estado de Temporal (job o campaña) → estado de la web, para pintarlo con StatusBadge. */
export function execTone(s: string): TaskStatus {
  switch (s) {
    case "RUNNING":
      return "running";
    case "COMPLETED":
      return "done";
    case "CANCELED":
      return "rejected";
    case "FAILED":
    case "TERMINATED":
    case "TIMED_OUT":
      return "failed";
    default:
      return "pending";
  }
}

export const EXEC_LABEL: Record<string, string> = {
  RUNNING: "En curso",
  COMPLETED: "Terminado",
  FAILED: "Fallido",
  CANCELED: "Cancelado",
  TERMINATED: "Detenido",
  TIMED_OUT: "Caducado",
  CONTINUED_AS_NEW: "Continuado",
};
export const execLabel = (s: string) => EXEC_LABEL[s] ?? s;

/** Estado de un gate → estado de la web. */
export const GATE_TONE: Record<string, TaskStatus> = {
  pending: "awaiting_approval",
  approved: "done",
  rejected: "rejected",
  timeout: "failed",
  cancelled: "rejected",
};
export const GATE_STATUS_LABEL: Record<string, string> = {
  pending: "Pendiente",
  approved: "Aprobado",
  rejected: "Cambios pedidos",
  timeout: "Caducado",
  cancelled: "Cancelado",
};

export const CAPABILITY_LABEL: Record<string, string> = {
  "gen.image": "Imagen generada",
  "gen.video": "Vídeo generado",
  "gen.voice": "Voz en off",
  "timeline.preview": "Preview de montaje",
  "timeline.conform": "Conformado en la NLE",
  "render.master": "Render de master",
  "gfx.overlay": "Grafismo (overlay)",
  "render.master_overlay": "Master con overlay",
};
export const capabilityLabel = (c: string) => CAPABILITY_LABEL[c] ?? c;

export const ROLE_LABEL: Record<string, string> = {
  "creative-director": "Dirección creativa",
  producer: "Producción",
  "data-wrangler": "DIT / datos",
  "story-editor": "Montaje",
  colorist: "Color",
  "sound-designer": "Sonido",
  "finishing-editor": "Acabado",
  "motion-designer": "Grafismo",
  "genai-artist": "IA generativa",
  "voice-artist": "Voz en off",
  "social-strategist": "Estrategia social",
  "qa-supervisor": "QA",
};
export const roleLabel = (r: string) => ROLE_LABEL[r] ?? r;

export const LAYER_LABEL = { bronze: "Bronze", silver: "Silver", gold: "Gold" } as const;

/** Tratamientos por vídeo (ADR-0009): Nueva campaña, revisión del plan y detalle de campaña. */
export const EDIT_LABEL: Record<VideoTreatments["edit"], string> = {
  auto: "Que decida la IA",
  new_edit: "Montaje nuevo con cortes",
  keep_edit: "Mantener mi montaje",
};
export const TREATMENT_LABEL = {
  captions: "Subtítulos",
  motion: "Gráficos y animaciones",
  voiceover: "Voz en off",
  genai: "Planos generados con IA",
  images: "Imágenes y portada",
  grade_mix: "Color y sonido",
  resolve_session: "Terminar en Resolve conmigo",
} as const;
export const INTENSITY_LABEL: Record<VideoTreatments["intensity"], string> = {
  light: "Ligero",
  medium: "Medio",
  full: "A fondo",
};

/** Lo que pidió la persona para un vídeo, en palabras (vacío si no marcó nada). */
export function treatmentsSummary(t: Partial<VideoTreatments> | undefined): string[] {
  if (!t) return [];
  const out = t.edit && t.edit !== "auto" ? [EDIT_LABEL[t.edit]] : [];
  for (const [k, label] of Object.entries(TREATMENT_LABEL)) if (t[k as keyof typeof TREATMENT_LABEL]) out.push(label);
  return out;
}

/** Una línea para la revisión del plan y el detalle: "Pediste: Subtítulos · Voz en off · Intensidad: Medio". */
export function treatmentsLine(t: Partial<VideoTreatments>): string {
  const asked = treatmentsSummary(t);
  const intensity = `Intensidad: ${(t.intensity && INTENSITY_LABEL[t.intensity]) ?? INTENSITY_LABEL.medium}`;
  return asked.length ? `Pediste: ${asked.join(" · ")} · ${intensity}` : `${EDIT_LABEL.auto} · ${intensity}`;
}

/** Lo que lleva un entregable del plan, en palabras. */
export function deliverableWork(d: DeliverableSpec): string[] {
  const out = [d.edit_mode === "overlay_on_base" ? EDIT_LABEL.keep_edit : EDIT_LABEL.new_edit];
  if (d.needs_captions) out.push(TREATMENT_LABEL.captions);
  if (d.needs_motion) out.push(TREATMENT_LABEL.motion);
  if (d.needs_voiceover) out.push(TREATMENT_LABEL.voiceover);
  if (d.needs_genai) out.push(TREATMENT_LABEL.genai);
  if (d.needs_thumbnail) out.push(TREATMENT_LABEL.images);
  if (d.needs_grade_mix) out.push(TREATMENT_LABEL.grade_mix);
  if (d.resolve_session) out.push(TREATMENT_LABEL.resolve_session);
  return out;
}

/** Etapas de una campaña en orden: el riel de la página de campaña y del resumen. */
export const CAMPAIGN_STAGES = [
  "branch",
  "silver",
  "creative_plan",
  "production_plan",
  "producing",
  "final_review",
  "promote_gold",
  "done",
] as const;

/**
 * Los pasos de un vídeo tal como los vive quien lo crea: las etapas de infraestructura (rama, material) se agrupan
 * en «Preparar», el plan de producción va con el plan creativo y las rondas de QA con la producción.
 */
export const CREATIVE_STEPS = [
  { key: "prepare", label: "Preparar", hint: "Se ordena tu material y se transcribe lo que se dice", stages: ["init", "branch", "silver"] },
  { key: "plan", label: "Plan creativo", hint: "El estudio propone idea, gancho y estructura; tú lo apruebas", stages: ["creative_plan", "production_plan"] },
  { key: "produce", label: "Producción", hint: "Montaje, grafismo, subtítulos y sonido; cada pieza pasa control de calidad", stages: ["producing"] },
  { key: "review", label: "Revisión final", hint: "Ves el vídeo terminado y das el visto bueno", stages: ["final_review"] },
  { key: "done", label: "Listo", hint: "Descárgalo para cada red, con las instrucciones para subirlo", stages: ["promote_gold", "done", "completed"] },
] as const;

/** Índice del paso creativo de una etapa (−1 si no es ninguno: cancelada, fallida…). */
export function creativeStep(stage: string | null | undefined): number {
  if (!stage) return -1;
  const s = stage.startsWith("qa") ? "producing" : stage;
  return CREATIVE_STEPS.findIndex((st) => (st.stages as readonly string[]).includes(s));
}

/** Tiempo relativo corto («hace 5 min»). */
export function ago(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  const rtf = new Intl.RelativeTimeFormat("es", { numeric: "auto" });
  if (Math.abs(s) < 60) return rtf.format(-s, "second");
  if (Math.abs(s) < 3600) return rtf.format(-Math.round(s / 60), "minute");
  if (Math.abs(s) < 86400) return rtf.format(-Math.round(s / 3600), "hour");
  return rtf.format(-Math.round(s / 86400), "day");
}

/** Qué hace un agente, en palabras (oficina de Agentes). */
export const AGENT_STATE_LABEL: Record<string, string> = {
  idle: "Libre",
  working: "Empezando",
  typing: "Trabajando",
  reading: "Leyendo",
  waiting_gpu: "Esperando GPU",
  waiting_human: "Esperando revisión",
  error: "Con error",
};
/** Estado de agente → tono de StatusBadge. */
export const AGENT_STATE_TONE: Record<string, TaskStatus> = {
  idle: "pending",
  working: "running",
  typing: "running",
  reading: "running",
  waiting_gpu: "awaiting_approval",
  waiting_human: "awaiting_approval",
  error: "failed",
};
