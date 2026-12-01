/**
 * Tipos de la API de studio (espejo de studio/models.py y de las respuestas de studio/api/main.py).
 * Con la API levantada, `npm run gen:api` genera src/lib/openapi.d.ts para contrastarlos.
 */
export type TaskStatus = "pending" | "running" | "awaiting_approval" | "done" | "failed" | "rejected" | "skipped";
export const TASK_STATUSES: TaskStatus[] = ["pending", "running", "awaiting_approval", "done", "failed", "rejected", "skipped"];

export interface AssetRef {
  layer: "bronze" | "silver" | "gold";
  path: string;
  branch?: string;
  kind: string;
  url?: string; // presignada (1 h), la añade la API para reproducir o descargar
}

/** Entregable promovido a gold: su manifiesto y las piezas que se publican (GET /campaigns/{id}/results). */
export interface CampaignResult {
  deliverable_id: string;
  video_id: string;
  platform: string;
  version: number;
  manifest_path: string;
  qa: QAReport | null;
  outputs: AssetRef[];
  final: { master: AssetRef | null; captions: AssetRef | null; copy: AssetRef | null };
  /** Paquete de publicación (fase 5); null en campañas anteriores. */
  publish?: PublishPackage | null;
}

/** Una variante del paquete: fabricada (con medidas y fichero) o saltada (con motivo). */
export interface PublishVariant {
  id: string;
  label?: string; // paquetes anteriores no lo traen: se muestra el id
  profile: string;
  recommended?: boolean;
  optional?: boolean;
  why: string;
  path: string;
  file?: AssetRef;
  width?: number;
  height?: number;
  fps?: number;
  codec?: string;
  video_mbps?: number;
  size_mb?: number;
  problems?: string[];
  skipped?: string;
}

export interface PublishPackage {
  platform: string;
  network: string;
  recommended: string;
  variants: PublishVariant[];
  guide: string[];
}

export interface VideoTopic {
  id: string;
  title: string;
  topic: string;
  notes: string;
  source_assets: AssetRef[];
  platforms: string[];
  language?: "es" | "en" | null; // el estado la trae ya heredada de la campaña
  voice_id?: string; // "" = sin voz
  treatments?: VideoTreatments; // campañas anteriores a ADR-0009 no la traen
}

/** Qué pidió la persona que se haga con el vídeo (ADR-0009). false / "auto" = lo decide la IA. */
export interface VideoTreatments {
  edit: "auto" | "new_edit" | "keep_edit";
  captions: boolean;
  motion: boolean;
  voiceover: boolean;
  genai: boolean;
  images: boolean;
  grade_mix: boolean;
  resolve_session?: boolean; // ADR-0010: solo si la instalación tiene estación de Resolve
  intensity: "light" | "medium" | "full";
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
  needs_genai?: boolean;
  needs_voiceover?: boolean;
  needs_motion?: boolean;
  needs_captions?: boolean;
  needs_thumbnail?: boolean;
  needs_grade_mix?: boolean;
  resolve_session?: boolean;
  edit_mode?: "full_edit" | "overlay_on_base";
  intensity?: "light" | "medium" | "full";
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
  checks: { name: string; passed: boolean; detail: string; items?: string[] }[];
  blocking_issues: string[];
}

export interface StatusView {
  stage: string;
  paused?: boolean;
  cancelled?: boolean;
  budget_usd?: number;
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

export type GateKind = "creative-plan" | "task" | "final-review" | "task-failed" | "budget" | "resolve-session";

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
  status: "pending" | "approved" | "rejected" | "timeout" | "cancelled";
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
  api_docs: string;
  comfyui: string;
}

/** Servicios de la plataforma y dónde vive el material (GET /services). */
export interface ServiceInfo {
  id: string;
  name: string;
  url: string;
  purpose: string;
  /** ids de comprobaciones de /ops/health que dicen si funciona */
  checks: string[];
  endpoint?: string;
  enabled?: boolean;
  /** Solo en `resolve`: hay estación para la sesión interactiva (ADR-0010). */
  session?: boolean;
}

export interface StorageLayer {
  layer: "bronze" | "silver" | "gold";
  branch: string;
  pattern: string;
  what: string;
  url: string;
}

export interface ServicesReport {
  services: ServiceInfo[];
  storage: {
    repo: string;
    bucket: string;
    lakefs_url: string;
    main_branch: string;
    campaign_branch: string;
    persistent: boolean;
    data_dir: string;
    layers: StorageLayer[];
  };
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
  label?: string; // nombre legible ("Imagen → vídeo"); el id de la plantilla es la clave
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

export interface BrandSource {
  type: "manual" | "seed" | "dtcg" | "url" | "figma" | string;
  url: string;
  license: string;
  imported_at: string;
  by: string;
}

/** Fila de la lista de kits (última versión; 0 = semilla de config/brand sin publicar). */
export interface BrandKit {
  id: string;
  name: string;
  version: number;
  versions: number[];
  description: string;
  colors: Record<string, string>;
  fonts: Record<string, string>;
  motion: Record<string, number>;
  source: BrandSource;
  logos: number;
}

export interface FontFile {
  family: string;
  weight: number;
  style: string;
  file: string;
  license: string;
  source: string;
}

export interface BrandChecks {
  contrast: { fg: string; bg: string; ratio: number; min: number; ok: boolean }[];
  colorblind: { simulation: string; pair: string[]; distance: number; ok: boolean }[];
  warnings: string[];
}

/** Kit completo (ficha y editor). */
export interface BrandKitDetail {
  id: string;
  name: string;
  version: number;
  versions: number[];
  description: string;
  colors: Record<string, string>;
  fonts: Record<string, string>;
  font_files: FontFile[];
  logos: { variant: string; file: string }[];
  motion: Record<string, number>;
  overlay: Record<string, unknown>;
  audio: Record<string, unknown>;
  generation: Record<string, string>;
  consistency_anchors: string[];
  source: BrandSource;
  checks: BrandChecks;
  logo_files: { variant: string; file: string; asset: AssetRef }[];
  font_assets: (FontFile & { asset: AssetRef })[];
}

export interface BrandImport {
  kit: Partial<Pick<BrandKitDetail, "colors" | "fonts" | "motion" | "overlay" | "audio" | "generation" | "consistency_anchors" | "name" | "description">>;
  mapping: Record<string, string>;
  unmapped: { path: string; type: string | null; value: unknown }[];
  missing: string[];
  tokens: number;
  source: string;
  kind?: "tokens" | "page";
  logos?: string[];
  suggested_name?: string;
  url?: string;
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
  /** es | en | pt (sale del acento) */
  language: string;
  owner: string;
  lexicon_terms: number;
  /** Tiene documento de consentimiento (opcional, ADR-0008). */
  consent: boolean;
  error: string;
}

/** Función dramática de un bloque de voz: decide el preset de expresividad. */
export type VoiceFunction = "hook" | "desarrollo" | "cierre";
export const VOICE_FUNCTIONS: VoiceFunction[] = ["hook", "desarrollo", "cierre"];
export type VoiceParam = "exaggeration" | "cfg_weight" | "temperature";
export type VoicePreset = Record<VoiceParam, number>;

export interface VoiceVersion {
  version: number;
  display_name: string;
  accent: string;
  language: string;
  owner: string;
  notes: string;
  lexicon: Record<string, string>;
  presets: Record<VoiceFunction, VoicePreset>;
  custom_presets: Partial<Record<VoiceFunction, Partial<VoicePreset>>>;
  model: string;
  consent: boolean;
  reference: AssetRef;
  consent_file: AssetRef | null;
}

export interface VoiceDetail {
  id: string;
  latest: number;
  versions: VoiceVersion[];
  revoked: { by: string; reason: string; at: string } | null;
}

export interface VoiceBatchRow {
  workflow_id: string;
  batch_id: string;
  version: number;
  status: ExecStatus;
  takes: number;
  text: string;
  requested_by: string;
  started_at: string | null;
}

export interface TakeQa {
  duration_s?: number;
  wer?: number;
  long_gaps_s?: number[];
  heard?: string;
  lufs?: number | null;
  true_peak_dbtp?: number | null;
  duration_ratio?: number;
  passed?: boolean;
}

export interface Take {
  take_id: string;
  seed: number;
  overrides: Partial<VoicePreset>;
  status: "pending" | "generating" | "measuring" | "done" | "failed";
  tts_job: string;
  qa_job: string;
  audio_path: string;
  audio?: AssetRef;
  qa: TakeQa;
  error: string;
  rating: { stars?: number; favorite?: boolean; notes?: string };
}

export interface VoiceBatch {
  batch_id: string;
  voice_id: string;
  version: number;
  text: string;
  status: "running" | "done";
  branch?: string;
  takes: Take[];
}

export interface VoiceDraft {
  lexicon: Record<string, string>;
  presets: Partial<Record<VoiceFunction, Partial<VoicePreset>>>;
  notes: string;
  base_version: number;
  saved: boolean;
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
  url?: string; // con /assets?previews=true: firmada, para la miniatura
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

/** Playground (GET /playground/sessions). */
export interface PlaygroundSessionRow {
  sid: string;
  title: string;
  owner: string;
  created: string;
  runs: number;
  mockups: number;
  archived: boolean;
}

export interface PlaygroundRun {
  run_id: string;
  kind: "template" | "voice";
  capability: string;
  template: string;
  params: Record<string, unknown>;
  seeds: number[];
  provider: string;
  brand: string;
  jobs: string[];
  job_views: JobDetail[];
  created: string;
  by: string;
  note: string;
  promoted: { campaign_id: string; video_id: string; paths: string[]; by: string; at: string }[];
}

export interface PlaygroundMockup {
  mockup_id: string;
  platform: string;
  base_path: string;
  overlay_path: string;
  job: string;
  out_path: string;
  created: string;
  job_view: JobDetail | null;
}

export interface PlaygroundSession {
  sid: string;
  title: string;
  owner: string;
  created: string;
  archived: boolean;
  branch: string;
  runs: PlaygroundRun[];
  mockups: PlaygroundMockup[];
}

/** Marco de una red para el mockup (GET /platforms/{id}/mockup), en píxeles de su resolución. */
export interface MockupSpec {
  platform: string;
  aspect: string;
  width: number;
  height: number;
  zones: { id: string; label: string; x: number; y: number; w: number; h: number }[];
}

export interface PlaygroundRunRequest {
  kind: "template" | "voice";
  template?: string;
  params: Record<string, unknown>;
  input_assets?: Record<string, string>;
  seeds: number[];
  provider?: string | null;
  confirm_paid?: boolean;
  brand?: string;
  voice_id?: string;
  function?: string;
  note?: string;
}

/** Qué hace ahora un rol (ACTIVITY_SNAPSHOT `studio.agent` y GET /agents/state). */
export type AgentState = "idle" | "working" | "typing" | "reading" | "waiting_gpu" | "error";

export interface AgentNow {
  role: string;
  state: AgentState;
  tool?: string;
  task_id?: string;
  campaign_id?: string;
  deliverable_id?: string;
  video_id?: string;
  run_id?: string;
  /** Gate pendiente de este rol (bocadillo «!» en la oficina). */
  gate_id?: string;
}

/** Último evento de cada rol (GET /agents/state). */
export interface AgentsState {
  roles: Record<string, { type: string; role: string; name?: string; task_id?: string; campaign_id?: string;
    deliverable_id?: string; video_id?: string; run_id?: string; at: string }>;
}

/** Resultado de subir un fichero de material a bronze (POST /assets/upload). */
export interface MaterialUpload {
  asset: AssetRef;
  /** Ya existía en esa ruta: bronze es inmutable, no se reemplazó. */
  skipped: boolean;
  probe: { duration_s?: number; width?: number; height?: number };
}

/** Referencia de estilo (ADR-0012): tarjeta de la biblioteca. Las cifras salen de las medidas. */
export interface ReferenceCard {
  ref_id: string;
  video: string;
  name: string;
  note: string;
  archived: boolean;
  /** Medida (cifras disponibles). */
  measured: boolean;
  /** Con lectura de la línea gráfica (necesita al modelo). */
  analyzed: boolean;
  /** Etapa del análisis en curso o del último: measuring | reading | done | failed ("" si no hay). */
  stage: string;
  summary: string;
  tone: string;
  energy: string;
  duration_s: number | null;
  asl_s: number | null;
  wpm: number | null;
  subtitles: boolean;
  palette: string[];
}

export interface GraphicElement {
  kind: string;
  description: string;
  position: string;
  frequency: string;
}

export interface StyleInterpreted {
  summary: string;
  tone: string;
  energy: string;
  visual_references: string[];
  graphic_elements: GraphicElement[];
  font_class: string;
  caption_animation: string;
  caption_highlight: string;
  caption_background: string;
  transitions_notes: string;
  hook_pattern: string;
  structure: string[];
  moves_to_steal: string[];
  avoid: string[];
}

export interface ReferenceStatus {
  ref_id: string;
  stage: "measuring" | "reading" | "done" | "failed";
  error: string;
}

export interface ReferenceDetail extends ReferenceCard {
  // measured: medidas tal cual (secciones rhythm, speech, text, motion, transitions, color, audio, format)
  // interpreted null: solo lo medido (la lectura de diseño aún no está o falló)
  style: { ref_id: string; measured: Record<string, Record<string, unknown>>; interpreted: StyleInterpreted | null } | null;
  style_md: string;
  sheets: AssetRef[];
  video_asset: AssetRef;
  status: ReferenceStatus | null;
}

export interface BenchmarkRow {
  metric: string;
  label: string;
  unit: string;
  values: Record<string, number>;
  mean: number;
  min: number;
  max: number;
  cv: number;
}

export interface Benchmark {
  title: string;
  references: string[];
  metrics: BenchmarkRow[];
  shared: string[];
  distinct: string[];
  common_graphic_elements: string[];
  missing: string[];
  path: string;
}
