/**
 * Tipos de la API de studio (espejo de studio/models.py y de las respuestas de studio/api/main.py).
 * Con la API levantada, `npm run gen:api` genera src/lib/openapi.d.ts para contrastarlos.
 */
export type TaskStatus = "pending" | "running" | "awaiting_approval" | "done" | "failed" | "rejected";
export const TASK_STATUSES: TaskStatus[] = ["pending", "running", "awaiting_approval", "done", "failed", "rejected"];

export interface AssetRef {
  layer: "bronze" | "silver" | "gold";
  path: string;
  branch?: string;
  kind: string;
  url?: string; // presignada, la añade la API para vídeo/imagen
}

export interface VideoTopic {
  id: string;
  title: string;
  topic: string;
  notes: string;
  source_assets: AssetRef[];
  platforms: string[];
}

export interface DeliverableSpec {
  id: string;
  video_id: string;
  name: string;
  platform: string;
  duration_s: number;
  aspect: string;
  hook: string;
  narrative: string;
}

export interface CreativePlan {
  brief_id: string;
  concept: string;
  key_message: string;
  look_and_feel: string;
  sound_direction: string;
  deliverables: DeliverableSpec[];
  risks: string[];
}

export interface TaskSpec {
  id: string;
  role: string;
  objective: string;
  depends_on: string[];
  acceptance_criteria: string[];
  human_gate: boolean;
}

export interface QAReport {
  deliverable_id: string;
  passed: boolean;
  checks: { name: string; passed: boolean; detail: string }[];
  blocking_issues: string[];
}

export interface StatusView {
  stage: string;
  pending_gates: string[];
  tasks: Record<string, TaskStatus>;
  children: string[];
  cost_usd: number;
  cost_by_role: Record<string, number>;
  title: string;
  videos: VideoTopic[];
  creative_plan: CreativePlan | null;
  video_id: string;
  deliverable: DeliverableSpec | null;
  graph: { deliverable_id: string; tasks: TaskSpec[] } | null;
  qa: QAReport | null;
}

export interface CampaignStatus extends StatusView {
  campaign: string;
  temporal_status: string;
  children_status: Record<string, StatusView | { error: string }>;
  links: { temporal: string; langfuse: string; lakefs: string; kitsu: string };
}

export interface CampaignRow {
  campaign_id: string;
  title: string;
  videos: number;
  created_at: string | null;
  temporal_status: string;
  stage: string | null;
  pending_gates: number;
  cost_usd: number | null;
}

export type GateKind = "creative-plan" | "task" | "final-review";

export interface Gate {
  id: string;
  kind: GateKind;
  title: string;
  campaign_id: string;
  video_id: string;
  deliverable_id: string;
  task_id: string;
  role: string;
  review_in: "web" | "kitsu";
  kitsu_url: string;
  payload: Record<string, unknown>;
  acceptance_criteria: string[];
  status: "pending" | "approved" | "rejected" | "timeout";
  decided_by: string;
  notes: string;
  history: { id: string; status: string; decided_by: string; notes: string }[];
}

export interface Platform {
  id: string;
  aspect: string;
  resolution: [number, number];
  ideal_duration_s?: [number, number];
}

export interface Links {
  temporal: string;
  lakefs: string;
  langfuse: string;
  kitsu: string;
}

/** Gate en la bandeja global (GET /gates): sin payload, con el título de su campaña. */
export type InboxGate = Omit<Gate, "payload" | "history"> & { campaign_title: string };

export interface Provider {
  queue: string;
  activity: string;
  templates: string;
  paid: boolean;
  requires: string[];
  available: boolean;
}

export interface Capability {
  description: string;
  default_provider: string;
  overflow: { provider: string; after_s: number } | null;
  providers: Record<string, Provider>;
}

export interface TemplateParam {
  type?: string;
  default?: unknown;
  description?: string;
  [k: string]: unknown;
}

export interface GenerationTemplate {
  family: "image" | "video" | "voice" | string;
  description: string;
  params: Record<string, TemplateParam>;
  implementations: string[];
  preferred_provider: string;
}

export interface OverlayTemplate {
  engine: "reelkit" | "hyperframes" | string;
  description: string;
  params: Record<string, unknown>;
  path: string;
}

export interface Templates {
  generation: Record<string, GenerationTemplate>;
  overlay: Record<string, OverlayTemplate>;
}

export interface BrandKit {
  id: string;
  name: string;
  colors: Record<string, string>;
  fonts: Record<string, string>;
  motion: Record<string, number | string>;
}

export interface Agent {
  name: string;
  description: string;
  tools: string[];
  skills: string[];
  queue: string;
  model: string;
  mcp: string[];
  providers: Record<string, string>;
}

export interface Voice {
  id: string;
  version: number;
  display_name: string;
  accent: string;
  owner: string;
  lexicon_terms: number;
  error: string;
}

/** Estado de Temporal de un job o de una campaña. */
export type ExecStatus = "RUNNING" | "COMPLETED" | "FAILED" | "CANCELED" | "TERMINATED" | "TIMED_OUT" | "CONTINUED_AS_NEW" | string;

export interface JobRow {
  job: string;
  status: ExecStatus;
  capability: string;
  provider: string;
  template: string;
  campaign_id: string;
  project: string;
  branch: string;
  requested_by: string;
  started_at: string | null;
  closed_at: string | null;
}

export interface JobDetail {
  job: string;
  status: ExecStatus;
  error?: string;
  hint?: string;
  result?: { job_id: string; capability: string; provider: string; ok: boolean; outputs: AssetRef[]; detail: Record<string, unknown> };
}

export interface LakeAsset {
  path: string;
  kind: string;
  layer: "bronze" | "silver" | "gold";
  branch: string;
}

export type HealthStatus = "ok" | "warn" | "fail" | "skip";

export interface HealthCheck {
  id: string;
  area: string;
  status: HealthStatus;
  summary: string;
  detail: Record<string, unknown>;
  hint: string;
}

export interface HealthReport {
  status: HealthStatus;
  at: string;
  duration_ms: number;
  counts: Record<HealthStatus, number>;
  checks: HealthCheck[];
}
