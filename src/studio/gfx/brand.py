"""Brand kit para el grafismo. Acepta una referencia fijada por la campaña:

    "colombianizando"                       semilla de config/brand (o la última publicada si hay lago)
    "colombianizando@3" / {"id": .., "version": 3}   versión exacta del lago (bronze/_brand/<id>/v3)

Una versión fijada es inmutable: se cachea. Sin versión se lee la semilla (determinista, sin red).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any


def parse_ref(ref: Any) -> tuple[str, int]:
    if isinstance(ref, dict):
        return str(ref.get("id") or "colombianizando"), int(ref.get("version") or 0)
    s = str(ref or "colombianizando").strip()
    # tolera la ruta del fichero ("config/brand/colombianizando.yaml"): el id es el nombre del kit
    s = s.split("/")[-1]
    if s.endswith((".yaml", ".yml")) and "@" not in s:
        s = s.rsplit(".", 1)[0]
    elif "@" in s and s.split("@", 1)[0].endswith((".yaml", ".yml")):
        base, v = s.split("@", 1)
        s = base.rsplit(".", 1)[0] + "@" + v
    if "@" in s:
        kit_id, v = s.split("@", 1)
        return kit_id, int(v.lstrip("v") or 0)
    return s, 0


@lru_cache(maxsize=64)
def _pinned(kit_id: str, version: int) -> dict[str, Any]:
    from studio.brand.library import load_kit
    from studio.medallion.store import MediaStore
    return load_kit(kit_id, version, MediaStore()).render_dict()


def load_brand(ref: Any = "colombianizando") -> dict[str, Any]:
    from studio.brand.library import seed_kit, seeds

    kit_id, version = parse_ref(ref)
    if version > 0:
        return _pinned(kit_id, version)
    data = seeds().get(kit_id)
    if data is None:
        raise KeyError(f"Brand kit '{kit_id}' no existe en config/brand/ (fija una versión publicada: {kit_id}@N)")
    return {**data, **seed_kit(kit_id).render_dict(), "fonts": data.get("fonts", {})}
