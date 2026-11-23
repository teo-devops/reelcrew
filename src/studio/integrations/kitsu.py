"""Kitsu como sala de revisión de media (picture lock, look, versión final).

Ida  (activity `publish_gate_to_kitsu`): el gate se publica como tarea de Kitsu con el preview de silver
      en estado "WFA" (waiting for approval). Proyecto = campaña, secuencia = vídeo, plano = entregable,
      tipo de tarea = rol. En `data.studio_gate_id` queda el id del gate.
Vuelta (worker `studio-kitsu-bridge`, ver edge/kitsu_bridge.py): "Done" aprueba el gate; "Retake" lo
      rechaza con el último comentario como notas para el agente.

Sin STUDIO_KITSU_URL la activity devuelve KitsuRef vacío y el gate se revisa en la web.
"""

from __future__ import annotations

import logging
import tempfile
import threading
from pathlib import Path
from typing import Any

from temporalio import activity

from studio.config import get_settings
from studio.models import AssetRef, GateInfo, KitsuRef

log = logging.getLogger("studio.kitsu")
_lock = threading.Lock()

STATUS_WAITING = "wfa"
APPROVE_STATUSES = {"done"}
REJECT_STATUSES = {"retake"}


def decision_from_status(status_short_name: str, last_comment: str = "", person: str = "") -> dict[str, Any] | None:
    """Traduce un estado de Kitsu a una decisión de gate (puro). None = todavía sin decidir."""
    s = (status_short_name or "").lower()
    if s in APPROVE_STATUSES:
        return {"approved": True, "notes": last_comment.strip(), "by": person or "kitsu"}
    if s in REJECT_STATUSES:
        notes = last_comment.strip() or "Retake en Kitsu sin comentario: revisa las anotaciones del preview."
        return {"approved": False, "notes": f"[Kitsu] {notes}", "by": person or "kitsu"}
    return None


def pick_preview(info: GateInfo) -> AssetRef | None:
    """El último vídeo (o imagen) que produjo la tarea es lo que se revisa."""
    outputs = [AssetRef.model_validate(o) for o in info.payload.get("outputs", [])]
    for kinds in (("video",), ("image",)):
        cands = [o for o in outputs if o.kind in kinds]
        if cands:
            return cands[-1]
    return None


def public_url(url: str) -> str:
    s = get_settings()
    return url.replace(s.kitsu_url.rstrip("/"), s.kitsu_public_url.rstrip("/"), 1) if s.kitsu_url else url


def login() -> Any:
    """Sesión gazu (cliente global). Llamar con _lock tomado."""
    import gazu

    s = get_settings()
    gazu.set_host(f"{s.kitsu_url.rstrip('/')}/api")
    gazu.set_event_host(s.kitsu_url.rstrip("/"))
    gazu.log_in(s.kitsu_user, s.kitsu_password)
    return gazu


def _get_or_create(get, create):  # noqa: ANN001 - helper local
    return get() or create()


def _publish(info: GateInfo, preview_file: Path | None) -> KitsuRef:
    with _lock:
        gazu = login()
        project = _get_or_create(lambda: gazu.project.get_project_by_name(info.campaign_id),
                                 lambda: gazu.project.new_project(info.campaign_id, production_type="short"))
        seq_name = info.video_id or "video"
        seq = _get_or_create(lambda: gazu.shot.get_sequence_by_name(project, seq_name),
                             lambda: gazu.shot.new_sequence(project, seq_name))
        shot_name = info.deliverable_id or "deliverable"
        shot = _get_or_create(lambda: gazu.shot.get_shot_by_name(seq, shot_name),
                              lambda: gazu.shot.new_shot(project, seq, shot_name,
                                                         description=info.payload.get("summary", "")[:500]))
        ttype = _get_or_create(lambda: gazu.task.get_task_type_by_name(info.role, for_entity="Shot"),
                               lambda: gazu.task.new_task_type(info.role, for_entity="Shot"))
        if ttype["id"] not in {t["id"] for t in gazu.project.get_project_task_types(project)}:
            gazu.project.add_task_type(project, ttype, priority=1)   # que se vea como columna del proyecto
        # Una tarea de Kitsu por tarea del grafo (no por rol): dos gates del mismo rol no se pisan.
        name = info.task_id or "main"
        task = _get_or_create(lambda: gazu.task.get_task_by_entity(shot, ttype, name=name),
                              lambda: gazu.task.new_task(shot, ttype, name=name))
        gazu.task.update_task_data(task, {"studio_gate_id": info.id, "studio_task_id": info.task_id})
        wfa = gazu.task.get_task_status_by_short_name(STATUS_WAITING)
        criteria = "\n".join(f"- {c}" for c in info.acceptance_criteria)
        text = (f"**{info.title}**\n\n{info.payload.get('summary', '')}\n\n"
                + (f"Criterios de aceptación:\n{criteria}\n\n" if criteria else "")
                + "Done = aprobar · Retake + comentario = rechazar con notas para el agente.\n"
                + f"`gate: {info.id}`")
        comment = gazu.task.add_comment(task, wfa, text)
        if preview_file is not None:
            gazu.task.add_preview(task, comment, str(preview_file))
        return KitsuRef(url=public_url(gazu.task.get_task_url(task)), task_id=task["id"])


@activity.defn
def publish_gate_to_kitsu(info: GateInfo) -> KitsuRef:
    """Síncrona a propósito (descarga + gazu bloquean): corre en el ThreadPoolExecutor del worker."""
    s = get_settings()
    if not s.kitsu_url:
        return KitsuRef()
    ref = pick_preview(info)
    with tempfile.TemporaryDirectory() as tmp:
        local: Path | None = None
        if ref is not None:
            from studio.medallion.store import MediaStore
            activity.heartbeat("descargando preview")
            local = MediaStore().get_file(ref, Path(tmp) / Path(ref.path).name)
        activity.heartbeat("publicando en Kitsu")
        out = _publish(info, local)
    log.info("gate %s publicado en Kitsu: %s", info.id, out.url)
    return out
