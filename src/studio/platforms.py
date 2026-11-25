"""Carga de especificaciones de plataforma y routing de roles."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import yaml

from studio.config import get_settings


def _load(name: str) -> dict[str, Any]:
    path = get_settings().repo_root / "config" / name
    return yaml.safe_load(os.path.expandvars(path.read_text(encoding="utf-8")))


@lru_cache
def platforms() -> dict[str, dict[str, Any]]:
    return _load("platforms.yaml")


@lru_cache
def routing() -> dict[str, Any]:
    return _load("routing.yaml")


@lru_cache
def review() -> dict[str, Any]:
    return _load("review.yaml")


def review_target(kind: str, role: str = "", cfg: dict[str, Any] | None = None) -> str:
    """'web' o 'kitsu' para un gate. Dentro de un workflow pasa `cfg` (el que quedó en el historial)."""
    cfg = review() if cfg is None else cfg
    if kind != "task":
        return cfg.get("kinds", {}).get(kind, cfg.get("default", "web"))
    return cfg.get("roles", {}).get(role, cfg.get("default", "web"))


def platform_spec(platform: str) -> dict[str, Any]:
    specs = platforms()
    if platform not in specs:
        raise KeyError(f"Plataforma desconocida '{platform}'. Disponibles: {sorted(specs)}")
    return specs[platform]


def queue_for_role(role: str) -> str:
    """Cola del rol; si sus ajustes obligatorios (`requires`) no están, su `fallback_queue` (ADR-0009)."""
    r = routing()["roles"][role]
    if r.get("fallback_queue") and not provider_available(r):
        return r["fallback_queue"]
    return r["queue"]


@lru_cache
def capabilities() -> dict[str, Any]:
    return _load("capabilities.yaml")["capabilities"]


def provider_available(spec: dict[str, Any]) -> bool:
    """Un provider se ofrece solo si sus ajustes obligatorios (`requires`) están configurados."""
    settings = get_settings()
    return all(getattr(settings, r, "") for r in spec.get("requires", []))


def choose_route(capability: str, *, explicit: str | None = None, campaign: dict[str, str] | None = None,
                 role: str = "", template: str = "") -> dict[str, Any]:
    """Elige provider (y desborde) para un job. Puro sobre la config cargada: el workflow lo llama
    desde una local activity para que la decisión quede en el historial.

    Prioridad: explícito > campaña > rol > plantilla > default_provider. Solo entre providers
    configurados y que implementan la plantilla. Un provider de pago nunca se elige por defecto.
    """
    from studio.integrations.templates import implementations, list_templates

    caps = capabilities()
    if capability not in caps:
        raise KeyError(f"Capacidad desconocida '{capability}'. Disponibles: {sorted(caps)}")
    c = caps[capability]
    impls = set(implementations().get(template, {})) if template else None
    if template and not impls:
        raise KeyError(f"Plantilla desconocida '{template}'")

    def usable(p: str | None) -> bool:
        spec = c["providers"].get(p or "")
        return bool(spec) and provider_available(spec) and (impls is None or spec.get("templates") in impls)

    if explicit:
        if not usable(explicit):
            raise ValueError(f"{capability}: el proveedor '{explicit}' no está configurado o no implementa "
                             f"la plantilla '{template}'. Usables: {sorted(p for p in c['providers'] if usable(p))}")
        chosen, reason = explicit, "explicit"
    else:
        role_prefs = (routing()["roles"].get(role, {}) or {}).get("providers", {}) if role else {}
        tpl_pref = list_templates()[template]["preferred_provider"] if template else ""
        options = [((campaign or {}).get(capability), "campaign"), (role_prefs.get(capability), "role"),
                   (tpl_pref, "template"), (c["default_provider"], "default")]
        found = next(((p, why) for p, why in options if p and usable(p)), None)
        if found is None:   # ninguna preferencia sirve: el primero gratuito que implemente la plantilla
            free = [p for p, spec in c["providers"].items() if not spec.get("paid") and usable(p)]
            if not free:
                raise ValueError(f"{capability}: ningún proveedor configurado implementa '{template}'")
            found = (free[0], "fallback")
        chosen, reason = found

    spec = c["providers"][chosen]
    route: dict[str, Any] = {"provider": chosen, "activity": spec["activity"], "queue": spec["queue"],
                             "reason": reason, "paid": bool(spec.get("paid")), "overflow": None}
    ov = c.get("overflow") or {}
    # Desborde solo desde una cola propia (gratuita) hacia otro provider configurado.
    if ov and not spec.get("paid") and ov.get("provider") != chosen and usable(ov.get("provider")):
        ospec = c["providers"][ov["provider"]]
        route["overflow"] = {"provider": ov["provider"], "activity": ospec["activity"], "queue": ospec["queue"],
                             "after_s": int(ov.get("after_s", 600))}
    return route


def resolve_capability(capability: str, provider: str | None = None) -> tuple[str, str, str]:
    """Devuelve (provider, activity, queue) para una capacidad (sin plantilla ni preferencias)."""
    caps = capabilities()
    if capability not in caps:
        raise KeyError(f"Capacidad desconocida '{capability}'. Disponibles: {sorted(caps)}")
    c = caps[capability]
    prov = provider or c["default_provider"]
    if prov not in c["providers"]:
        raise KeyError(f"{capability}: proveedor '{prov}' no configurado ({sorted(c['providers'])})")
    p = c["providers"][prov]
    return prov, p["activity"], p["queue"]
