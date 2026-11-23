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
