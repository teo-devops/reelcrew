/** Cliente de la API (vía el proxy /api de este mismo servidor). */
import type {
  Agent,
  BrandKit,
  CampaignRow,
  CampaignStatus,
  Capability,
  Gate,
  HealthReport,
  InboxGate,
  JobDetail,
  JobRow,
  LakeAsset,
  Links,
  Platform,
  Templates,
  Voice,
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

export const api = {
  campaigns: () => call<CampaignRow[]>("/campaigns"),
  campaign: (id: string) => call<CampaignStatus>(`/campaigns/${encodeURIComponent(id)}`),
  submit: (brief: unknown) =>
    call<{ campaign_id: string }>("/campaigns", { method: "POST", body: JSON.stringify(brief) }),
  gate: (id: string) => call<Gate>(`/gates/${encodeURIComponent(id)}`),
  campaignGates: (id: string) => call<{ gates: Gate[] }>(`/campaigns/${encodeURIComponent(id)}/gates?all=true`),
  decide: (id: string, approved: boolean, notes: string) =>
    call<{ ok: boolean }>(`/gates/${encodeURIComponent(id)}`, {
      method: "POST",
      body: JSON.stringify({ approved, notes }),
    }),
  platforms: () => call<Platform[]>("/platforms"),
  assets: (prefix = "bronze/", branch = "") =>
    call<LakeAsset[]>(`/assets?${new URLSearchParams({ prefix, ...(branch ? { branch } : {}) })}`),
  inbox: (status: "pending" | "all" = "pending") => call<InboxGate[]>(`/gates?status=${status}`),
  capabilities: () => call<Record<string, Capability>>("/capabilities"),
  templates: () => call<Templates>("/templates"),
  brandKits: () => call<BrandKit[]>("/brand-kits"),
  agents: () => call<Agent[]>("/agents"),
  voices: () => call<Voice[]>("/voices"),
  jobs: (campaignId = "") =>
    call<JobRow[]>(`/jobs${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`),
  health: () => call<HealthReport>("/ops/health"),
  job: (id: string) => call<JobDetail>(`/jobs/${encodeURIComponent(id)}`),
  links: () => call<Links>("/links"),
  activityUrl: (id: string) => `/api/campaigns/${encodeURIComponent(id)}/activity`,
};
