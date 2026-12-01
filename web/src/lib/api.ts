/** Cliente de la API (vía el proxy /api de este mismo servidor). */
import type {
  Agent,
  Benchmark,
  ReferenceCard,
  ReferenceDetail,
  AgentsState,
  BrandChecks,
  BrandImport,
  BrandKit,
  BrandKitDetail,
  CampaignResult,
  CampaignRow,
  CampaignStatus,
  Capability,
  Gate,
  HealthReport,
  InboxGate,
  JobDetail,
  JobRow,
  LakeAsset,
  MaterialUpload,
  Links,
  MockupSpec,
  Platform,
  PlaygroundRunRequest,
  PlaygroundSession,
  PlaygroundSessionRow,
  ServicesReport,
  Templates,
  Voice,
  VoiceBatch,
  VoiceBatchRow,
  VoiceDetail,
  VoiceDraft,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

const REVIEWER_KEY = "studio.reviewer";

/** Nombre de quien revisa (hasta que haya SSO): se guarda en este navegador. */
export function reviewer(): string {
  try {
    return localStorage.getItem(REVIEWER_KEY) ?? "";
  } catch {
    return "";
  }
}
export function setReviewer(name: string) {
  try {
    localStorage.setItem(REVIEWER_KEY, name);
  } catch {
    /* sin almacenamiento: se pedirá de nuevo */
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "content-type": "application/json", "x-studio-user": reviewer(), ...init?.headers },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      // FastAPI: texto, o lista de errores de validación ({loc, msg}) -> frases legibles
      detail =
        typeof body.detail === "string"
          ? body.detail
          : Array.isArray(body.detail)
            ? body.detail
                .map((e: { loc?: unknown[]; msg?: string }) => `${(e.loc ?? []).slice(1).join(".")}: ${e.msg ?? ""}`)
                .join("; ")
            : JSON.stringify(body.detail);
    } catch {
      /* cuerpo no JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

function errorDetail(body: unknown, fallback: string): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d))
    return d.map((e: { loc?: unknown[]; msg?: string }) => `${(e.loc ?? []).slice(1).join(".")}: ${e.msg ?? ""}`).join("; ");
  return d ? JSON.stringify(d) : fallback;
}

/**
 * Subida multipart con progreso (XHR: fetch no informa del envío). `onProgress` recibe 0..1.
 * No se pone content-type: el navegador añade el boundary del multipart.
 */
export function upload<T>(path: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api${path}`);
    xhr.setRequestHeader("x-studio-user", reviewer());
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onerror = () => reject(new ApiError(0, "No hay conexión con la API"));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* cuerpo no JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else reject(new ApiError(xhr.status, errorDetail(body, xhr.statusText || `Error ${xhr.status}`)));
    };
    xhr.send(form);
  });
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
});
const v = (id: string) => `/voices/${encodeURIComponent(id)}`;
const pg = (sid: string) => `/playground/sessions/${encodeURIComponent(sid)}`;

export const api = {
  campaigns: () => call<CampaignRow[]>("/campaigns"),
  campaign: (id: string) => call<CampaignStatus>(`/campaigns/${encodeURIComponent(id)}`),
  submit: (brief: unknown) =>
    call<{ campaign_id: string }>("/campaigns", { method: "POST", body: JSON.stringify(brief) }),
  gate: (id: string) => call<Gate>(`/gates/${encodeURIComponent(id)}`),
  campaignResults: (id: string) =>
    call<{ results: CampaignResult[] }>(`/campaigns/${encodeURIComponent(id)}/results`),
  campaignGates: (id: string) => call<{ gates: Gate[] }>(`/campaigns/${encodeURIComponent(id)}/gates?all=true`),
  decide: (id: string, approved: boolean, notes: string, action = "") =>
    call<{ ok: boolean }>(`/gates/${encodeURIComponent(id)}`, {
      method: "POST",
      body: JSON.stringify({ approved, notes, action }),
    }),
  controlCampaign: (id: string, action: "pause" | "resume" | "cancel", reason = "") =>
    call<{ campaign_id: string; action: string }>(`/campaigns/${encodeURIComponent(id)}/${action}`, json("POST", { reason })),
  agentsState: (campaignId = "") =>
    call<AgentsState>(`/agents/state${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`),
  activityAllUrl: (campaignId = "") =>
    `/api/activity${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`,
  platforms: () => call<Platform[]>("/platforms"),
  assets: (prefix = "bronze/", branch = "", previews = false) =>
    call<LakeAsset[]>(
      `/assets?${new URLSearchParams({ prefix, ...(branch ? { branch } : {}), ...(previews ? { previews: "true" } : {}) })}`,
    ),
  inbox: (status: "pending" | "all" = "pending") => call<InboxGate[]>(`/gates?status=${status}`),
  capabilities: () => call<Record<string, Capability>>("/capabilities"),
  templates: () => call<Templates>("/templates"),
  brandKits: () => call<BrandKit[]>("/brand-kits"),
  brandKit: (id: string, version?: number) =>
    call<BrandKitDetail>(`/brand-kits/${encodeURIComponent(id)}${version !== undefined ? `?version=${version}` : ""}`),
  checkColors: (colors: Record<string, string>) => call<BrandChecks>("/brand-kits/check", json("POST", { colors })),
  importBrand: (body: { source: "dtcg" | "url" | "figma"; doc?: unknown; url?: string; figma_token?: string; mapping?: Record<string, string> }) =>
    call<BrandImport>("/brand-kits/import", json("POST", body)),
  googleFont: (family: string) =>
    call<{ family: string; license: string; accepted: boolean }>(`/brand-kits/fonts/google/${encodeURIComponent(family)}`),
  publishBrand: (id: string, form: FormData, onProgress?: (f: number) => void) =>
    upload<{ id: string; version: number; checks: BrandChecks }>(`/brand-kits/${encodeURIComponent(id)}/versions`, form, onProgress),
  brandTokensUrl: (id: string, version?: number) =>
    `/api/brand-kits/${encodeURIComponent(id)}/tokens.json${version !== undefined ? `?version=${version}` : ""}`,
  brandCssUrl: (id: string, version?: number) =>
    `/api/brand-kits/${encodeURIComponent(id)}/brand.css${version !== undefined ? `?version=${version}` : ""}`,
  agents: () => call<Agent[]>("/agents"),
  uploadMaterial: (form: FormData, onProgress?: (f: number) => void) =>
    upload<MaterialUpload>("/assets/upload", form, onProgress),
  materialProjects: () => call<string[]>("/assets/projects"),
  references: (archived = false) => call<ReferenceCard[]>(`/references${archived ? "?archived=true" : ""}`),
  updateReference: (id: string, body: { name?: string; note?: string; archived?: boolean }) =>
    call<{ name: string; note: string; archived: boolean }>(`/references/${encodeURIComponent(id)}`, json("PATCH", body)),
  benchmarks: () => call<Benchmark[]>("/references/benchmarks"),
  reference: (id: string) => call<ReferenceDetail>(`/references/${encodeURIComponent(id)}`),
  uploadReference: (form: FormData, onProgress?: (f: number) => void) =>
    upload<{ ref_id: string; video: string; workflow_id: string }>("/references", form, onProgress),
  reanalyzeReference: (id: string) => call<{ ref_id: string; workflow_id: string }>(`/references/${encodeURIComponent(id)}/analyze`, json("POST", {})),
  compareReferences: (body: { ref_ids: string[]; title: string }) => call<Benchmark>("/references/compare", json("POST", body)),
  voices: () => call<Voice[]>("/voices"),
  voice: (id: string) => call<VoiceDetail>(v(id)),
  createVoice: (form: FormData, onProgress?: (f: number) => void) =>
    upload<{ id: string; version: number; warnings: string[] }>("/voices", form, onProgress),
  publishVoiceVersion: (id: string, body: { reference_path?: string; lexicon?: Record<string, string>; presets?: unknown; notes?: string }) =>
    call<{ id: string; version: number }>(`${v(id)}/versions`, json("POST", body)),
  revokeVoice: (id: string, reason: string) => call<{ by: string; reason: string; at: string }>(`${v(id)}/revoke`, json("POST", { reason })),
  prepareReference: (id: string, body: { version?: number; denoise: boolean; start_s: number; max_s: number }) =>
    call<{ job_id: string; out_path: string; branch: string }>(`${v(id)}/prepare`, json("POST", body)),
  startVoiceBatch: (id: string, body: { text: string; function: string; version?: number; seeds: number[]; grid: Record<string, number[]> }) =>
    call<{ batch_id: string; workflow_id: string; takes: number; branch: string }>(`${v(id)}/batches`, json("POST", body)),
  voiceBatches: (id: string) => call<VoiceBatchRow[]>(`${v(id)}/batches`),
  voiceBatch: (id: string, batchId: string) => call<VoiceBatch>(`${v(id)}/batches/${encodeURIComponent(batchId)}`),
  rateTake: (id: string, batchId: string, takeId: string, body: { stars: number; favorite: boolean; notes: string }) =>
    call<{ stars: number; favorite: boolean }>(
      `${v(id)}/batches/${encodeURIComponent(batchId)}/takes/${encodeURIComponent(takeId)}`,
      json("PATCH", body),
    ),
  voiceDraft: (id: string) => call<VoiceDraft>(`${v(id)}/draft`),
  saveVoiceDraft: (id: string, body: Pick<VoiceDraft, "lexicon" | "presets" | "notes">) =>
    call<{ ok: boolean }>(`${v(id)}/draft`, json("PUT", body)),
  playgroundSessions: () => call<PlaygroundSessionRow[]>("/playground/sessions"),
  createPlaygroundSession: (title: string) => call<{ sid: string; branch: string }>("/playground/sessions", json("POST", { title })),
  playgroundSession: (sid: string) => call<PlaygroundSession>(pg(sid)),
  patchPlaygroundSession: (sid: string, body: { title?: string; archived?: boolean }) =>
    call<{ ok: boolean }>(pg(sid), json("PATCH", body)),
  startPlaygroundRun: (sid: string, body: PlaygroundRunRequest) =>
    call<{ run_id: string; jobs: string[]; branch: string; brand: string }>(`${pg(sid)}/runs`, json("POST", body)),
  exportMockup: (sid: string, body: { platform: string; base_path: string; overlay_path?: string; overlay_start?: number }) =>
    call<{ mockup_id: string; job: string; out_path: string }>(`${pg(sid)}/mockups`, json("POST", body)),
  promoteRun: (sid: string, runId: string, body: { campaign_id: string; video_id: string; paths: string[] }) =>
    call<{ promoted: { path: string }[] }>(`${pg(sid)}/runs/${encodeURIComponent(runId)}/promote`, json("POST", body)),
  mockupSpec: (platform: string) => call<MockupSpec>(`/platforms/${encodeURIComponent(platform)}/mockup`),
  jobs: (campaignId = "") =>
    call<JobRow[]>(`/jobs${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`),
  health: () => call<HealthReport>("/ops/health"),
  job: (id: string) => call<JobDetail>(`/jobs/${encodeURIComponent(id)}`),
  links: () => call<Links>("/links"),
  services: () => call<ServicesReport>("/services"),
  activityUrl: (id: string) => `/api/campaigns/${encodeURIComponent(id)}/activity`,
};
