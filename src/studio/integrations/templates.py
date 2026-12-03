"""Plantillas de generación: un nombre lógico, una implementación por familia de proveedor.

    workflows/comfyui/<plantilla>/      workflow.json + manifest.yaml   (comfy-local, comfy-remote, runpod)
    workflows/higgsfield/<plantilla>/   manifest.yaml (modelo + mapeo de parámetros al cuerpo de la API)

Si `broll_i2v` existe en las dos carpetas, el agente pide `broll_i2v` y el proveedor elegido decide qué
implementación se usa. Los agentes nunca editan grafos ni cuerpos de API: rellenan parámetros tipados de
plantillas aprobadas por el equipo.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from studio.config import get_settings

FAMILIES = ("comfyui", "higgsfield")
log = logging.getLogger("studio.templates")


def workflows_dir() -> Path:
    return get_settings().repo_root / "workflows"


def load_manifest(kind: str, name: str) -> dict[str, Any]:
    path = workflows_dir() / kind / name / "manifest.yaml"
    if not path.exists():
        raise KeyError(f"La plantilla '{name}' no tiene implementación para {kind}")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def ready(kind: str, manifest: dict[str, Any]) -> bool:
    """Una implementación de Higgsfield sin `model` real es un ejemplo a completar: no se ofrece."""
    if kind == "higgsfield":
        model = str(manifest.get("model") or "")
        return bool(model) and "<" not in model
    return True


def implementations() -> dict[str, dict[str, dict[str, Any]]]:
    """{plantilla: {familia: manifest}} para todas las familias (solo implementaciones listas)."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for kind in FAMILIES:
        base = workflows_dir() / kind
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir() and (p / "manifest.yaml").exists()):
            m = load_manifest(kind, d.name)
            if ready(kind, m):
                out.setdefault(d.name, {})[kind] = m
    return out


def list_templates() -> dict[str, dict[str, Any]]:
    """Vista para agentes y personas: familia (image/video), parámetros e implementaciones disponibles."""
    out: dict[str, dict[str, Any]] = {}
    for name, impls in implementations().items():
        first = next(iter(impls.values()))
        families = {m.get("family", "image") for m in impls.values()}
        if len(families) > 1:   # una plantilla mal definida no debe tumbar el enrutado de todas
            log.error("Plantilla '%s' ignorada: sus implementaciones no coinciden en familia %s", name, families)
            continue
        preferred = next((m["provider"] for m in impls.values() if m.get("provider")), "")
        params: dict[str, Any] = {}
        for m in impls.values():
            for k, v in (m.get("params") or {}).items():
                params.setdefault(k, {kk: vv for kk, vv in v.items() if kk != "target"})
        out[name] = {"family": first.get("family", "image"), "label": first.get("label") or name,
                     "description": first.get("description", ""),
                     "params": params, "implementations": sorted(impls),
                     "preferred_provider": preferred}
    return out


def template_family(name: str) -> str:
    t = list_templates().get(name)
    if t is None:
        raise KeyError(f"Plantilla desconocida '{name}'. Disponibles: {sorted(list_templates())}")
    return t["family"]
