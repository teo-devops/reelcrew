"""Plantillas de grafismo aprobadas: workflows/reelkit/<plantilla>/ (manifest.yaml + panels.py) y
workflows/hyperframes/<plantilla>/ (manifest.yaml + proyecto HyperFrames).

Van aparte de las plantillas de generación (studio.integrations.templates): esas mapean a gen.<familia>;
estas a la capacidad gfx.overlay. Los paneles son código revisado en PR; los jobs solo rellenan
parámetros (los del manifest `defaults`, sobrescritos por los del plan).
"""

from __future__ import annotations

import copy
import importlib.util
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

from studio.config import get_settings

ENGINES = ("reelkit", "hyperframes")


def _dir(engine: str) -> Path:
    return get_settings().repo_root / "workflows" / engine


def list_overlay_templates() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for engine in ENGINES:
        base = _dir(engine)
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if (p / "manifest.yaml").exists()):
            m = yaml.safe_load((d / "manifest.yaml").read_text(encoding="utf-8")) or {}
            out[d.name] = {"engine": engine, "description": m.get("description", ""),
                           "params": m.get("params", {}), "path": str(d.relative_to(get_settings().repo_root))}
    return out


def manifest(name: str) -> dict[str, Any]:
    t = list_overlay_templates().get(name)
    if t is None:
        raise KeyError(f"Plantilla de grafismo desconocida '{name}'. Disponibles: {sorted(list_overlay_templates())}")
    return yaml.safe_load((get_settings().repo_root / t["path"] / "manifest.yaml").read_text(encoding="utf-8"))


def resolve_params(name: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """defaults del manifest + parámetros del job (claves de primer nivel; `cues` y `glossary` se fusionan)."""
    m = manifest(name)
    out = copy.deepcopy(m.get("defaults", {}))
    for k, v in (params or {}).items():
        if k in ("cues", "glossary") and isinstance(v, dict):
            out[k] = {**out.get(k, {}), **v}
        else:
            out[k] = v
    missing = [k for k, spec in (m.get("params") or {}).items() if spec.get("required") and k not in out]
    if missing:
        raise ValueError(f"Plantilla '{name}': faltan parámetros {missing}")
    return out


@lru_cache
def panels_module(name: str) -> ModuleType:
    t = list_overlay_templates().get(name)
    if t is None or t["engine"] != "reelkit":
        raise KeyError(f"'{name}' no es una plantilla reelkit")
    path = get_settings().repo_root / t["path"] / "panels.py"
    spec = importlib.util.spec_from_file_location(f"studio_gfx_tpl_{name.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    if not isinstance(getattr(mod, "PANELS", None), dict):
        raise ValueError(f"{path}: falta PANELS = {{clave_bloque: función}}")
    return mod
