"""Descarga los pesos de las plantillas ComfyUI (config/models.yaml) a MODELS_DIR. Idempotente y reanudable.

    uv run --with huggingface_hub python scripts/models.py               # image, video y voice
    STUDIO_GPU_MODELS=image,voice uv run --with huggingface_hub python scripts/models.py
    MODELS_DIR=/mnt/nvme/comfy-models ...                                # por defecto ~/.cache/studio/comfy-models
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def plan(families: list[str]) -> list[dict]:
    spec = yaml.safe_load((ROOT / "config" / "models.yaml").read_text("utf-8"))["models"]
    unknown = sorted(set(families) - set(spec))
    if unknown:
        sys.exit(f"Familias desconocidas: {unknown}. Válidas: {sorted(spec)}")
    return [m for f in families for m in spec[f] or []]


def main() -> None:
    families = [f.strip() for f in os.environ.get("STUDIO_GPU_MODELS", "image,video,voice").split(",") if f.strip()]
    models_dir = Path(os.environ.get("MODELS_DIR") or Path.home() / ".cache/studio/comfy-models").expanduser()
    todo = [m for m in plan(families) if not (models_dir / m["dest"] / m["file"]).is_file()]
    for sub in ("checkpoints", "text_encoders", "vae", "loras"):
        (models_dir / sub).mkdir(parents=True, exist_ok=True)
    if not todo:
        print(f"Pesos al día en {models_dir} ({', '.join(families)})")
        return
    need = sum(m["size_gb"] for m in todo)
    free = shutil.disk_usage(models_dir).free / 1e9
    print(f"Descargando {len(todo)} fichero(s), {need:.1f} GB, a {models_dir} (libres: {free:.0f} GB)")
    if free < need + 5:
        sys.exit("No hay espacio suficiente (deja al menos 5 GB de margen)")
    from huggingface_hub import hf_hub_download

    for m in todo:
        print(f"  · {m['file']} ({m['size_gb']} GB) desde {m['repo']}", flush=True)
        hf_hub_download(m["repo"], m["file"], local_dir=models_dir / m["dest"])
        # hf_hub_download deja una caché .cache/ al lado: no la necesita ComfyUI
        shutil.rmtree(models_dir / m["dest"] / ".cache", ignore_errors=True)
    print("Pesos listos")


if __name__ == "__main__":
    main()
