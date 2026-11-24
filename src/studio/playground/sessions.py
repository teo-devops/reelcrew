"""Sesiones del Playground: experimentos de una persona en su rama `playground-<usuario>`.

    silver/_playground/<sid>/session.json        título, dueño, runs (con sus jobs) y mockups
    silver/_playground/<sid>/genai/<job>/...     salidas de los jobs (las escribe cada worker)

Un run = una petición con N variantes (semillas); cada variante es un job de capacidad normal, así que se
ve en Jobs, respeta colas y desborde, y deja metadatos (plantilla, parámetros, semilla) en su salida.
"""

from __future__ import annotations

import json
import re
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from studio.models import AssetRef, Layer

ROOT = "silver/_playground"
MAX_VARIANTS = 8
SID = re.compile(r"^s[0-9a-f]{8}$")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Run(BaseModel):
    run_id: str
    kind: Literal["template", "voice"]
    capability: str
    template: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    seeds: list[int] = Field(default_factory=list)
    provider: str = ""
    brand: str = ""                       # "<id>@<versión>" si se aplicó el estilo de una marca
    jobs: list[str] = Field(default_factory=list)
    created: str = Field(default_factory=now)
    by: str = ""
    note: str = ""
    promoted: list[dict[str, Any]] = Field(default_factory=list)


class Mockup(BaseModel):
    mockup_id: str
    platform: str
    base_path: str
    overlay_path: str = ""
    job: str = ""
    out_path: str = ""
    created: str = Field(default_factory=now)


class Session(BaseModel):
    sid: str
    title: str
    owner: str
    created: str = Field(default_factory=now)
    archived: bool = False
    runs: list[Run] = Field(default_factory=list)
    mockups: list[Mockup] = Field(default_factory=list)


def new_id(prefix: str) -> str:
    return f"{prefix}{secrets.token_hex(4)}"


def session_path(sid: str) -> str:
    if not SID.match(sid):
        raise ValueError(f"Sesión inválida '{sid}'")
    return f"{ROOT}/{sid}/session.json"


def load(store: Any, branch: str, sid: str) -> Session:
    path = session_path(sid)
    if not store.exists(path, branch):
        raise KeyError(f"Sesión no encontrada: {sid}")
    with tempfile.TemporaryDirectory() as tmp:
        f = store.get_file(AssetRef(layer=Layer.SILVER, path=path, branch=branch, kind="json"), Path(tmp) / "s.json")
        return Session.model_validate_json(f.read_text(encoding="utf-8"))


def save(store: Any, branch: str, session: Session, message: str) -> Session:
    store.put_json(session.model_dump(mode="json"), session_path(session.sid), branch)
    store.commit(branch, message, {"playground": session.sid})
    return session


def list_sessions(store: Any, branch: str) -> list[Session]:
    out = []
    for path in store.list(f"{ROOT}/", branch):
        if path.endswith("/session.json"):
            try:
                out.append(load(store, branch, path.split("/")[2]))
            except (KeyError, ValueError, json.JSONDecodeError):
                continue
    return sorted(out, key=lambda s: s.created, reverse=True)
