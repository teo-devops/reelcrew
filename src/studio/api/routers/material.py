"""Material: subir vídeos, fotos y audio a bronze desde la web (misma convención que `studio-ingest`).

    bronze/{proyecto}/{yyyy-mm-dd}/{origen}/{nombre}  +  {nombre}.probe.json (sha256 y ficha técnica)

Un fichero por petición (la web los sube uno detrás de otro, con progreso). Bronze es inmutable: si la ruta
ya existe, no se toca y se devuelve `skipped`.
"""

from __future__ import annotations

import asyncio
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from studio.api.deps import current_user, store
from studio.api.uploads import received

router = APIRouter(prefix="/assets", tags=["material"])
User = Annotated[str, Depends(current_user)]
SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _summary(probe: dict[str, Any], kind: str) -> dict[str, Any]:
    """Lo que la web enseña del fichero: duración y resolución (si ffprobe pudo leerlo)."""
    if not probe or "error" in probe:
        return {}
    video = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), {})
    out: dict[str, Any] = {}
    if kind != "image" and (dur := probe.get("format", {}).get("duration")):   # una foto "dura" 1 fotograma
        out["duration_s"] = round(float(dur), 2)
    if video.get("width"):
        out["width"], out["height"] = video["width"], video.get("height")
    return out


@router.post("/upload")
async def upload_material(user: User, file: Annotated[UploadFile, File()], project: Annotated[str, Form()],
                          device: Annotated[str, Form()], date_: Annotated[str, Form(alias="date")] = "") -> dict:
    """Sube un fichero de material a bronze (rama main) con su sidecar, como `studio-ingest`."""
    from studio.medallion.ingest import ingest_file

    if not SAFE.match(project):
        raise HTTPException(422, "Proyecto: letras, números, guiones y guiones bajos (p. ej. lanzamiento-x)")
    if not SAFE.match(device):
        raise HTTPException(422, "Origen: letras, números, guiones y guiones bajos (p. ej. movil, fx3-a)")
    try:
        shoot = date.fromisoformat(date_) if date_ else date.today()
    except ValueError as e:
        raise HTTPException(422, "Fecha inválida: usa AAAA-MM-DD") from e
    with received(file, "media") as up:
        name = Path(up.name).stem + f".{up.type}"     # extensión del tipo real, no la que traía
        try:
            r = await asyncio.to_thread(ingest_file, store(), up.path, project, device, shoot, name=name, by=user)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"No se pudo guardar en el lago: {e}") from e
    return {"asset": {"layer": "bronze", "path": r.path, "kind": r.kind, "branch": "main"},
            "skipped": r.skipped, "probe": _summary(r.probe, r.kind)}


@router.get("/projects")
async def projects() -> list[str]:
    """Proyectos que ya tienen material en bronze (para sugerirlos al subir)."""
    def load() -> list[str]:
        paths = store().list("bronze/", "main", limit=5000)
        return sorted({p.split("/")[1] for p in paths if p.count("/") >= 3 and not p.split("/")[1].startswith("_")})
    try:
        return await asyncio.to_thread(load)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudo leer el lago: {e}") from e
