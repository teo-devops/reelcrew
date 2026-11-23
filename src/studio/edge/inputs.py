"""Entradas y salidas de media de los jobs de generación, comunes a todos los proveedores ComfyUI.

Un job puede traer ficheros de entrada de dos formas:
  input_asset_path            -> una imagen, se mapea al parámetro `input_image` (formato original)
  input_assets {param: ruta}  -> varios ficheros, cada uno a su parámetro (p.ej. voz de referencia y
                                 locución guía en las plantillas de voz)
"""

from __future__ import annotations

from pathlib import Path

from studio.config import get_settings
from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob

VIDEO_EXT = {".mp4", ".webm", ".mov", ".gif"}
AUDIO_EXT = {".wav", ".flac", ".mp3", ".ogg", ".opus", ".m4a"}


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    return "image"


def job_inputs(job: CapabilityJob) -> dict[str, str]:
    """{parámetro de la plantilla: ruta lakeFS}."""
    p = job.params
    out = dict(p.get("input_assets") or {})
    if p.get("input_asset_path"):
        out.setdefault("input_image", p["input_asset_path"])
    return out


def fetch_input(store: MediaStore, path: str, branch: str, dest: Path) -> Path:
    """Descarga una entrada de la rama del job. Lo que se registró en `main` después de crear la rama de
    la campaña (p.ej. una voz nueva de la biblioteca) se lee de `main`."""
    if not store.exists(path, branch):
        branch = get_settings().lakefs_main_branch
    return store.get_file(AssetRef(layer=layer_of(path), path=path, branch=branch), dest)


def input_filename(job: CapabilityJob, param: str, path: str) -> str:
    """Nombre único en la carpeta input de ComfyUI: varios workers pueden compartir instancia."""
    return f"{job.id}_{param}{Path(path).suffix.lower()}"
