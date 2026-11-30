"""Tratamientos por vídeo (ADR-0009): lo que la persona marcó en el brief se cumple sí o sí.

La dirección creativa (LLM) decide lo no marcado; aquí, en código y de forma determinista:
  - `apply_treatments` fuerza en los entregables de cada vídeo lo que se pidió (tras el plan creativo);
  - `graph_problems` comprueba que el grafo de producción tiene una tarea para cada cosa pedida.
"""

from __future__ import annotations

from studio.models import CreativePlan, DeliverableSpec, Role, TaskGraph, VideoTopic


def apply_treatments(plan: CreativePlan, videos: list[VideoTopic], *,
                     resolve_session_enabled: bool = False) -> CreativePlan:
    by_id = {v.id: v for v in videos}
    for d in plan.deliverables:
        v = by_id.get(d.video_id)
        if v is None:
            continue
        t = v.treatments
        d.needs_captions = d.needs_captions or t.captions
        d.needs_motion = d.needs_motion or t.motion
        d.needs_voiceover = d.needs_voiceover or t.voiceover
        d.needs_genai = d.needs_genai or t.genai
        d.needs_thumbnail = d.needs_thumbnail or t.images
        d.intensity = t.intensity
        if t.edit == "new_edit":
            d.edit_mode, d.base_asset = "full_edit", ""
        elif t.edit == "keep_edit":
            d.edit_mode = "overlay_on_base"
            if not d.base_asset:
                d.base_asset = next(a.path for a in v.source_assets if a.kind == "video")
        # Color y sonido se trabajan sobre un montaje nuevo; con la base intacta no se toca su imagen.
        d.needs_grade_mix = (d.needs_grade_mix or t.grade_mix) and d.edit_mode == "full_edit"
        # Sesión en Resolve (ADR-0010): solo sobre un montaje nuevo (la base subida no se toca) y si hay estación
        if t.resolve_session:
            why = ("" if resolve_session_enabled and d.edit_mode == "full_edit" else
                   "esta instalación no tiene estación de Resolve (STUDIO_RESOLVE_SESSION_ENABLED)"
                   if not resolve_session_enabled else "mantiene el montaje subido: no hay timeline que acabar")
            d.resolve_session = not why
            if why:
                risk = f"{d.id}: sin sesión en Resolve ({why}); el master sale del acabado ffmpeg"
                if risk not in plan.risks:
                    plan.risks.append(risk)
    return plan


def normalize_graph(graph: TaskGraph, d: DeliverableSpec) -> TaskGraph:
    """Ajustes deterministas del grafo que no merecen rehacer el plan: con sesión en Resolve (ADR-0010) el
    master ffmpeg es un borrador, así que su tarea no pide gate humano (la sesión es la revisión final)."""
    if d.resolve_session:
        for t in graph.tasks:
            if t.id.startswith("render-master"):
                t.human_gate = False
    return graph


def _has(graph: TaskGraph, role: Role) -> bool:
    return any(t.role == role for t in graph.tasks)


def graph_problems(graph: TaskGraph, d: DeliverableSpec) -> list[str]:
    """Lo que falta (o sobra) en el grafo de un entregable según sus marcas."""
    out: list[str] = []
    need = [
        (d.needs_voiceover, Role.VOICE_ARTIST, "voz en off"),
        (d.needs_genai, Role.GENAI_ARTIST, "planos generados con IA"),
        (d.needs_motion or d.needs_captions, Role.MOTION_DESIGNER, "grafismo / subtítulos"),
    ]
    if d.needs_grade_mix:
        need += [(True, Role.COLORIST, "color"), (True, Role.SOUND_DESIGNER, "sonido")]
    for wanted, role, what in need:
        if wanted and not _has(graph, role):
            out.append(f"{d.id}: se pidió {what} y no hay tarea de {role.value}")
    if d.needs_thumbnail and not any("thumbnail" in t.id for t in graph.tasks):
        out.append(f"{d.id}: se pidió portada y no hay tarea 'thumbnail'")
    if d.edit_mode == "overlay_on_base":
        for role in (Role.STORY_EDITOR, Role.COLORIST):
            if _has(graph, role):
                out.append(f"{d.id}: mantiene el montaje subido (overlay_on_base) y no puede llevar {role.value}")
    return out
