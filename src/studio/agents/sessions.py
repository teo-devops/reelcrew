"""Sesiones del Agent SDK que sobreviven al pod (ADR-0007).

El CLI guarda cada conversación en ~/.claude/projects/<cwd>/<session_id>.jsonl, dentro del pod del worker,
que es efímero. Para que una revisión (feedback humano o de QA) retome la conversación del intento anterior
en vez de empezar de cero, el transcript se copia a silver de la rama de la campaña al terminar y se
restaura antes de reanudar.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from studio.models import AssetRef, Layer

log = logging.getLogger("studio.sessions")


def _projects_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"


def _project_for(cwd: Path) -> Path:
    # Mismo criterio que el CLI: la ruta absoluta con cada carácter no alfanumérico cambiado por "-"
    return _projects_dir() / "".join(c if c.isalnum() else "-" for c in str(cwd.resolve()))


def lake_path(campaign_id: str, session_id: str) -> str:
    return f"silver/_sessions/{campaign_id}/{session_id}.jsonl"


def save(store: Any, branch: str, campaign_id: str, session_id: str) -> str | None:
    """Sube el transcript de la sesión a la rama de la campaña. None si no se encuentra (no es un error)."""
    if not session_id:
        return None
    found = next(_projects_dir().glob(f"*/{session_id}.jsonl"), None)
    if found is None:
        return None
    path = lake_path(campaign_id, session_id)
    try:
        store.put_file(found, path, branch, kind="json")
        return path
    except Exception as e:  # noqa: BLE001 - perder la sesión solo cuesta empezar de cero
        log.warning("no se pudo guardar la sesión %s: %s", session_id, e)
        return None


def restore(store: Any, branch: str, campaign_id: str, session_id: str, cwd: Path) -> bool:
    """Deja el transcript donde el CLI lo busca. False si no hay copia: el agente empezará de cero."""
    if not session_id:
        return False
    target = _project_for(cwd) / f"{session_id}.jsonl"
    if target.exists():
        return True
    path = lake_path(campaign_id, session_id)
    try:
        if not store.exists(path, branch):
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        store.get_file(AssetRef(layer=Layer.SILVER, path=path, branch=branch, kind="json"), target)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("no se pudo restaurar la sesión %s: %s", session_id, e)
        return False
