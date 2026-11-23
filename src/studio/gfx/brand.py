"""Brand kits: config/brand/<marca>.yaml (colores, fuentes, movimiento, zonas del overlay)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from studio.config import get_settings


@lru_cache
def load_brand(name: str = "colombianizando") -> dict[str, Any]:
    path = get_settings().repo_root / "config" / "brand" / f"{name}.yaml"
    if not path.exists():
        raise KeyError(f"Brand kit '{name}' no existe en config/brand/")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
