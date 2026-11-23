/** Textos y formatos de la interfaz (español). */
import type { GateKind, TaskStatus } from "./types";

export const STATUS_LABEL: Record<TaskStatus, string> = {
  pending: "Pendiente",
  running: "En curso",
  awaiting_approval: "Esperando revisión",
  done: "Hecho",
  failed: "Fallido",
  rejected: "Rechazado",
};

const STAGE_LABEL: Record<string, string> = {
  init: "Iniciando",
  branch: "Preparando rama",
  silver: "Preparando material",
  creative_plan: "Plan creativo",
  production_plan: "Plan de producción",
  producing: "En producción",
  final_review: "Revisión final",
  promote_gold: "Publicando en gold",
  done: "Terminada",
  rejected: "Rechazada",
  failed: "Fallida",
  qa_passed: "QA superado",
  qa_failed: "QA fallido",
};

export function stageLabel(stage: string | null | undefined): string {
  if (!stage) return "—";
  if (stage.startsWith("qa#")) return `QA (ronda ${Number(stage.slice(3)) + 1})`;
  return STAGE_LABEL[stage] ?? stage;
}

export const GATE_KIND_LABEL: Record<GateKind, string> = {
  "creative-plan": "Plan creativo",
  task: "Tarea",
  "final-review": "Revisión final",
};

export const PLATFORM_LABEL: Record<string, string> = {
  tiktok: "TikTok",
  instagram_reels: "Instagram Reels",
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
