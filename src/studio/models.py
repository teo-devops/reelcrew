"""Contratos de dominio. Son el 'idioma común' entre humanos, agentes y workflows.

Flujo: Brief -> CreativePlan (dirección) -> TaskGraph por Deliverable (producción/control)
       -> TaskResult por tarea -> QAReport -> promoción a Gold.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

# Ids que acaban dentro de ids de workflows y de gates ("<wf>:<clave>:<n>") y en rutas de la API.
SAFE_ID = r"^[A-Za-z0-9_-]{1,64}$"


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:10]}"


class Layer(StrEnum):
    BRONZE = "bronze"   # raw: originales inmutables
    SILVER = "silver"   # normalizado/enriquecido: proxies, transcripciones, escenas, tags
    GOLD = "gold"       # entregables aprobados, listos para publicar


class Role(StrEnum):
    CREATIVE_DIRECTOR = "creative-director"
    PRODUCER = "producer"
    DATA_WRANGLER = "data-wrangler"
    STORY_EDITOR = "story-editor"          # decisiones de montaje (OTIO), sin NLE
    FINISHING_EDITOR = "finishing-editor"  # conform en NLE, integra color/audio/gfx, master
    COLORIST = "colorist"
    SOUND_DESIGNER = "sound-designer"
    GENAI_ARTIST = "genai-artist"
    VOICE_ARTIST = "voice-artist"          # locución con voces de la biblioteca (gen.voice)
    MOTION_DESIGNER = "motion-designer"
    SOCIAL_STRATEGIST = "social-strategist"
    QA_SUPERVISOR = "qa-supervisor"


class AssetRef(BaseModel):
    """Puntero a un objeto versionado en lakeFS: repo/branch/path."""

    layer: Layer
    path: str
    branch: str = "main"
    kind: str = "video"          # video | audio | image | transcript | timeline | json | other
    checksum: str | None = None
    meta: dict = Field(default_factory=dict)


# ---------------------------------------------------------------- Brief / Plan
class VideoTreatments(BaseModel):
    """Qué pide la persona que se haga con un vídeo (ADR-0009). Lo marcado es obligatorio para el plan;
    lo no marcado (False / "auto") lo decide la dirección creativa."""

    # auto: lo decide la IA · new_edit: montaje nuevo con cortes · keep_edit: se mantiene el montaje subido
    # y se trabaja encima (grafismo como capa, la base no se toca)
    edit: Literal["auto", "new_edit", "keep_edit"] = "auto"
    captions: bool = False          # subtítulos
    motion: bool = False            # gráficos y animaciones
    voiceover: bool = False         # voz en off generada
    genai: bool = False             # planos generados con IA
    images: bool = False            # imágenes y portada
    grade_mix: bool = False         # color y sonido
    # Sesión interactiva en DaVinci Resolve (ADR-0010): antes del QA, la persona ajusta color y mezcla en la
    # NLE con un agente y el master sale de ahí. Solo con montaje nuevo y si la instalación la habilita.
    resolve_session: bool = False
    # Cuánto se transforma: light = pulir lo que hay · medium = equilibrio · full = rehacer a fondo
    intensity: Literal["light", "medium", "full"] = "medium"

    def requested(self) -> list[str]:
        """Lo pedido explícitamente, para prompts y para la web."""
        names = ("captions", "motion", "voiceover", "genai", "images", "grade_mix", "resolve_session")
        return ([self.edit] if self.edit != "auto" else []) + [n for n in names if getattr(self, n)]


class VideoTopic(BaseModel):
    """Un vídeo de la campaña con su temática (p.ej. un episodio de vlog). Se publica en varias plataformas."""

    id: str = Field(default_factory=lambda: _id("vid"), pattern=SAFE_ID)
    title: str
    topic: str                                      # temática del vídeo
    notes: str = ""
    source_assets: list[AssetRef] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=list)   # vacío => las plataformas del brief
    # Idioma del vídeo (locución, copy y subtítulos) y su voz. Vacíos => los de la campaña (ADR-0008).
    language: Literal["es", "en"] | None = None
    voice_id: str = Field(default="", pattern=r"^$|^[a-z0-9][a-z0-9-]{1,47}$")
    treatments: VideoTreatments = Field(default_factory=VideoTreatments)
    # Estilo de referencia (ADR-0012): id de una referencia analizada (Biblioteca → Referencias). Vacío = el del brief
    style_reference: str = Field(default="", pattern=r"^$|^[a-z0-9][a-z0-9-]{1,63}$")

    @model_validator(mode="after")
    def _keep_edit_needs_material(self) -> VideoTopic:
        if self.treatments.edit == "keep_edit" and not any(a.kind == "video" for a in self.source_assets):
            raise ValueError(f"«Mantener mi montaje» en el vídeo '{self.title}' necesita un vídeo subido como material")
        return self


class Brief(BaseModel):
    id: str = Field(default_factory=lambda: _id("brf"), pattern=SAFE_ID)
    title: str
    objective: str                                  # qué queremos conseguir (negocio/creativo)
    audience: str = ""
    platforms: list[str] = Field(default_factory=lambda: ["tiktok", "instagram_reels", "youtube_shorts"])
    source_assets: list[AssetRef] = Field(default_factory=list)
    brand: str = "default"                         # id del brand kit (web → Marca); "default" = sin kit propio
    brand_version: int = Field(default=0, ge=0)     # versión fijada del kit; 0 = la última al lanzar la campaña
    # Nombres propios, productos y jerga de ESTA campaña (los de la marca ya están en su kit): ayudan a la
    # transcripción y fijan cómo se escriben en subtítulos y rótulos (ADR-0011).
    vocabulary: list[str] = Field(default_factory=list)
    # Estilo de referencia para toda la campaña (ADR-0012); cada vídeo puede llevar el suyo
    style_reference: str = Field(default="", pattern=r"^$|^[a-z0-9][a-z0-9-]{1,63}$")
    tone: str = ""
    deadline: datetime | None = None
    constraints: list[str] = Field(default_factory=list)
    require_human_gates: bool = True
    # Tope de gasto de la campaña en USD (agentes). 0 = el de la instalación (max_budget_usd_per_campaign).
    max_budget_usd: float = Field(default=0.0, ge=0)
    videos: list[VideoTopic] = Field(default_factory=list)   # 1 campaña -> N vídeos, cada uno con su temática
    # Proveedor preferido por capacidad para esta campaña, p.ej. {"gen.video": "higgsfield"}.
    generation_providers: dict[str, str] = Field(default_factory=dict)
    # Voz de la biblioteca para las locuciones de la campaña (bronze/_voices/<voice_id>/); vacío = sin voz.
    voice_id: str = Field(default="", pattern=r"^$|^[a-z0-9][a-z0-9-]{1,47}$")
    # Idioma por defecto de los vídeos (cada vídeo puede fijar el suyo).
    language: Literal["es", "en"] = "es"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _unique_videos(self) -> Brief:
        ids = [v.id for v in self.videos]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Ids de vídeo repetidos: {sorted({i for i in ids if ids.count(i) > 1})}")
        return self

    def effective_videos(self) -> list[VideoTopic]:
        """Vídeos de la campaña. Un brief sin vídeos (formato anterior) equivale a un único vídeo."""
        if self.videos:
            return [v.model_copy(update={"platforms": v.platforms or list(self.platforms),
                                         "language": v.language or self.language,
                                         "voice_id": v.voice_id or self.voice_id,
                                         "style_reference": v.style_reference or self.style_reference})
                    for v in self.videos]
        return [VideoTopic(id=f"vid_{self.id.removeprefix('brf_')}", title=self.title, topic=self.objective,
                           source_assets=list(self.source_assets), platforms=list(self.platforms),
                           language=self.language, voice_id=self.voice_id, style_reference=self.style_reference)]

    def all_source_assets(self) -> list[AssetRef]:
        """Material de la campaña y de todos sus vídeos, sin duplicados (por ruta)."""
        seen: dict[str, AssetRef] = {}
        for a in [*self.source_assets, *(a for v in self.effective_videos() for a in v.source_assets)]:
            seen.setdefault(a.path, a)
        return list(seen.values())


class DeliverableSpec(BaseModel):
    id: str = Field(default_factory=lambda: _id("dlv"))
    video_id: str = ""                              # VideoTopic al que pertenece
    name: str
    platform: str                                   # clave en config/platforms.yaml
    duration_s: float
    aspect: str                                     # "9:16", "16:9", "1:1", "4:5"
    hook: str = ""                                  # primeros 1-3 s
    narrative: str = ""                             # estructura / beats
    needs_genai: bool = False
    needs_voiceover: bool = False                   # lleva voz en off generada (rol voice-artist)
    needs_motion: bool = False
    needs_captions: bool = False                    # subtítulos (quemados o SRT según la plataforma)
    needs_thumbnail: bool = False                   # portada / miniatura
    needs_grade_mix: bool = False                   # color y mezcla de sonido (full_edit)
    resolve_session: bool = False                   # sesión interactiva en Resolve antes del QA (ADR-0010)
    intensity: Literal["light", "medium", "full"] = "medium"
    # full_edit: montaje desde material (OTIO -> conform -> master). overlay_on_base: la base ya llega
    # montada (p.ej. con subtítulos quemados): grafismo como capa + master sin NLE, la base no se toca.
    edit_mode: Literal["full_edit", "overlay_on_base"] = "full_edit"
    base_asset: str = ""                            # ruta lakeFS de la base montada (overlay_on_base)
    # Grafismo o subtítulos hechos fuera (.ass/.srt subidos con el vídeo, ADR-0011): capa obligatoria del master
    overlay_assets: list[str] = Field(default_factory=list)
    style_reference: str = ""                       # estilo de referencia del vídeo (ADR-0012)
    notes: str = ""


class CreativePlan(BaseModel):
    brief_id: str
    concept: str
    key_message: str
    look_and_feel: str                              # dirección de color / estética
    sound_direction: str
    deliverables: list[DeliverableSpec]
    risks: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- Task graph
class TaskSpec(BaseModel):
    id: str
    role: Role
    objective: str
    inputs: list[str] = Field(default_factory=list)          # ids de tareas previas o paths de assets
    depends_on: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    human_gate: bool = False                                 # pausa para aprobación humana tras ejecutar
    max_retries: int = 2


class TaskGraph(BaseModel):
    deliverable_id: str
    tasks: list[TaskSpec]


class ProductionPlan(BaseModel):
    """Salida del Producer: un TaskGraph independiente por entregable (fan-out)."""

    brief_id: str
    graphs: list[TaskGraph]


# ---------------------------------------------------------------- Results / QA
class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    DONE = "done"
    FAILED = "failed"
    REJECTED = "rejected"
    SKIPPED = "skipped"         # una persona decidió seguir sin ella (gate de fallo)


class TaskResult(BaseModel):
    task_id: str
    role: Role
    status: TaskStatus
    summary: str
    outputs: list[AssetRef] = Field(default_factory=list)
    cost_usd: float = 0.0
    session_id: str | None = None


class PackageInput(BaseModel):
    """Entrada del paquete de publicación (activity package_deliverable, cola studio-media)."""
    campaign_id: str
    branch: str
    deliverable: DeliverableSpec
    results: list[TaskResult]
    include_optional: bool = False      # variantes opcionales (p. ej. el archivo 4K)


# Iconos que los motores de grafismo saben pintar (pastillas de capítulo): vocabulario cerrado
CHAPTER_ICONS = ("none", "rack", "server", "chip", "fan", "heat", "check", "warning", "users", "tools", "book",
                 "plug", "box", "star", "money", "clock", "idea", "arrow")


class Chapter(BaseModel):
    start: float
    end: float
    headline: str                       # ≤ 4 palabras: es el rótulo de la pastilla
    detail: str = ""                    # subtítulo de la pastilla (opcional, ≤ 5 palabras)
    icon: str = "none"                  # de CHAPTER_ICONS


class Term(BaseModel):
    text: str                           # tal como se dice (aparece en la transcripción)
    cls: Literal["tech", "slang", "emphasis", "negative", "positive"]
    canonical: str = ""                 # cómo se escribe (vacío = text)


class Entity(BaseModel):
    canonical: str                      # «Home lab», «Raspberry Pi», «TECMOJO»
    variants: list[str] = Field(default_factory=list)   # como lo transcribió Whisper («homelab», «raspberri»)


class HookCandidate(BaseModel):
    sentence_id: str
    why: str


class SpokenCTA(BaseModel):
    text: str
    start: float = 0.0


class TranscriptSemantics(BaseModel):
    """Lo que dice un vídeo, estructurado una vez y usado por todos (ADR-0011): capítulos para las pastillas,
    términos por clase para colorear subtítulos, grafía canónica, ganchos y el CTA hablado."""
    summary: str = ""                   # una frase
    chapters: list[Chapter] = Field(default_factory=list)
    terms: list[Term] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    hook_candidates: list[HookCandidate] = Field(default_factory=list)
    cta: SpokenCTA | None = None


class GraphicElement(BaseModel):
    kind: Literal["pill", "lower_third", "title_card", "arrow", "callout", "emoji", "sticker", "progress_bar",
                  "icon", "frame", "logo", "counter", "other"]
    description: str
    position: Literal["top", "middle", "bottom", "left", "right", "full", "varies"] = "varies"
    frequency: Literal["rare", "regular", "constant"] = "regular"


class StyleProfile(BaseModel):
    """Lectura de diseño de un vídeo (ADR-0012). SOLO lo cualitativo: las cifras (ritmo, banda y tamaño del
    subtítulo, colores, transiciones, zooms, WPM…) vienen de las medidas y aquí no tienen campo, para que el
    modelo no pueda contradecirlas."""
    summary: str                                   # 2-3 frases: qué estilo es
    tone: str                                      # «didáctico cercano», «hype», «documental»…
    energy: Literal["low", "medium", "high"]
    visual_references: list[str] = Field(default_factory=list)
    graphic_elements: list[GraphicElement] = Field(default_factory=list)
    font_class: Literal["sans_bold", "sans_regular", "condensed", "serif", "display", "handwritten", "mono",
                        "mixed"] = "sans_bold"
    caption_animation: Literal["none", "pop", "fade", "typewriter", "bounce", "karaoke", "slide", "other"] = "none"
    caption_highlight: str = ""                    # regla de resaltado: «palabra clave en verde», «palabra activa»…
    caption_background: Literal["none", "box", "outline", "shadow", "mixed"] = "outline"
    transitions_notes: str = ""
    hook_pattern: str = ""                         # qué pasa en los 3 primeros segundos y por qué funciona
    structure: list[str] = Field(default_factory=list)      # beats en orden
    moves_to_steal: list[str] = Field(default_factory=list)  # lo concreto que conviene copiar
    avoid: list[str] = Field(default_factory=list)            # lo que no conviene copiar (o no encaja con la marca)


class ResolveSession(BaseModel):
    """Lo que preparó la estación: dónde está la sesión y con qué se rehace el master."""
    project: str
    timeline: str
    width: int
    height: int
    fps: float
    overlays: list[dict] = Field(default_factory=list)    # [{path, start}] de la receta del master ffmpeg
    master_path: str = ""          # el master del entregable al que sustituye (para versionar el siguiente)
    notes: list[str] = Field(default_factory=list)        # lo que no se pudo trasladar (p. ej. `selective`)


class ResolveSessionInput(BaseModel):
    """Entrada de las activities de la sesión en Resolve (cola resolve-jobs, ADR-0010)."""
    campaign_id: str
    branch: str
    deliverable: DeliverableSpec
    results: list[TaskResult]
    revision: int = 1
    session: ResolveSession | None = None      # la que preparó la estación (para renderizarla)


class QACheck(BaseModel):
    name: str
    passed: bool
    detail: str = ""
    items: list[str] = Field(default_factory=list)      # hallazgos uno a uno (p. ej. desvíos de style_match)


class QAReport(BaseModel):
    deliverable_id: str
    passed: bool
    checks: list[QACheck]
    blocking_issues: list[str] = Field(default_factory=list)
    # Tareas del grafo que hay que rehacer para resolver los bloqueos. Vacío = las tareas hoja.
    retry_tasks: list[str] = Field(default_factory=list)


class GateKind(StrEnum):
    CREATIVE_PLAN = "creative-plan"
    TASK = "task"
    FINAL_REVIEW = "final-review"
    TASK_FAILED = "task-failed"     # una tarea falló: reintentar, saltar o abortar el entregable
    BUDGET = "budget"               # el entregable agotó su parte del presupuesto: ampliar o parar
    RESOLVE_SESSION = "resolve-session"   # la persona termina el acabado en Resolve (o sigue sin Resolve)


class GateInfo(BaseModel):
    """Qué hay que revisar en un gate humano y cómo acabó. Lo consultan la web, el MCP y el puente de Kitsu."""

    id: str                                         # "<workflow_id>:<clave>:<n>"
    kind: GateKind
    title: str
    campaign_id: str
    video_id: str = ""
    deliverable_id: str = ""
    task_id: str = ""
    role: str = ""
    review_in: str = "web"                          # web | kitsu (config/review.yaml)
    kitsu_url: str = ""
    kitsu_task_id: str = ""
    payload: dict = Field(default_factory=dict)     # CreativePlan | TaskResult | resumen final (JSON)
    acceptance_criteria: list[str] = Field(default_factory=list)
    status: str = "pending"                         # pending | approved | rejected | timeout | cancelled
    decided_by: str = ""
    notes: str = ""

    @property
    def series(self) -> str:
        """Gate lógico sin el número de revisión: agrupa el historial de rechazos."""
        return self.id.rsplit(":", 1)[0]


class KitsuRef(BaseModel):
    """Dónde quedó publicado un gate en Kitsu. Vacío = Kitsu no configurado (el gate se revisa en la web)."""

    url: str = ""
    task_id: str = ""


class Approval(BaseModel):
    gate_id: str
    approved: bool
    notes: str = ""
    by: str = "human"
    # Solo en gates de fallo: "retry" | "skip" | "abort". Vacío = approved decide (true reintenta).
    action: str = ""


class Control(BaseModel):
    """Orden de una persona sobre una campaña en marcha (signal `control`)."""

    action: Literal["pause", "resume", "cancel"]
    by: str = "human"
    reason: str = ""


# ---------------------------------------------------------------- Capacidades (jobs)
class CapabilityJob(BaseModel):
    """Petición neutral a una herramienta. El agente pide 'qué'; capabilities.yaml decide 'quién/dónde'."""

    id: str = Field(default_factory=lambda: _id("job"))
    capability: str                         # p.ej. "gen.video", "timeline.conform"
    provider: str | None = None             # None => default_provider
    params: dict = Field(default_factory=dict)
    campaign_id: str = ""
    project: str = ""
    branch: str = "main"
    requested_by: str = ""                  # rol que lo pidió (trazabilidad)
    campaign_providers: dict[str, str] = Field(default_factory=dict)   # Brief.generation_providers


class CapabilityResult(BaseModel):
    job_id: str
    capability: str
    provider: str
    ok: bool
    outputs: list[AssetRef] = Field(default_factory=list)
    detail: dict = Field(default_factory=dict)
