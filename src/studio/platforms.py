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


def target_platforms() -> list[str]:
    """Redes a las que se puede apuntar un brief: sin los perfiles que solo son variantes de otra (`variant_of`)."""
    return sorted(k for k, v in platforms().items() if not v.get("variant_of"))


def publish_variants(platform: str, *, include_optional: bool = False) -> list[dict[str, Any]]:
    """Variantes que se entregan para una red (publish.variants); sin ellas, una: su propio perfil."""
    spec = platform_spec(platform)
    variants = (spec.get("publish") or {}).get("variants") or [
        {"id": "main", "label": "Master", "profile": platform, "recommended": True, "why": ""}]
    return [v for v in variants if include_optional or not v.get("optional")]


def publish_guide(platform: str) -> list[str]:
    return list((platform_spec(platform).get("publish") or {}).get("guide") or GENERIC_GUIDE)


GENERIC_GUIDE = [
    "Sube el fichero tal cual desde la app oficial de la red; evita pasarlo antes por apps que recompriman.",
    "Para llevarlo al móvil, envíalo como archivo (Drive, o Telegram como documento), nunca como vídeo de chat.",
    "Pega el copy y los hashtags del paquete.",
]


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


# ---------------------------------------------------------------- entrega (render y QA deterministas)
LAYOUT_PX = 1080          # ancho de referencia de safe_zone y del grafismo (se escala a la entrega)


def layout_scale(spec: dict[str, Any]) -> float:
    """Factor de la referencia 1080 a la resolución de entrega (1440 -> 1.333)."""
    return spec["resolution"][0] / LAYOUT_PX


def safe_zone_px(spec: dict[str, Any]) -> dict[str, int]:
    """safe_zone en píxeles de la resolución de entrega."""
    k = layout_scale(spec)
    return {key: round(v * k) for key, v in (spec.get("safe_zone") or {}).items()}


def delivery_fps(source_fps: float, spec: dict[str, Any]) -> float:
    """fps del master: el admitido más cercano a la fuente SIN pasarse de ella (no se inventan fotogramas).
    Una fuente por debajo de todos los admitidos sale al menor."""
    allowed = sorted(float(f) for f in spec.get("fps", [30]))
    below = [f for f in allowed if f <= source_fps + 0.01]
    if not below:
        return allowed[0]
    return min(below, key=lambda f: (abs(f - source_fps), -f))


def target_bitrate_mbps(spec: dict[str, Any], fps: float) -> float | None:
    """Bitrate objetivo por clase de fps ({30: x, 60: y}): la menor clase que cubre el fps; None = CRF."""
    table = {float(k): float(v) for k, v in (spec.get("bitrate_mbps") or {}).items()}
    if not table:
        return None
    fitting = [k for k in sorted(table) if fps <= k + 0.01]
    return table[fitting[0] if fitting else max(table)]


SPEC_CHECKS = ("resolution", "fps", "codec", "video_bitrate", "duration", "loudness", "true_peak", "black_frames")


def spec_problems(m: dict[str, Any], spec: dict[str, Any], **kw: Any) -> list[str]:
    """Qué incumple un master medido (gfx.composite.measure) frente a su plataforma. Vacío = cumple."""
    return [msg for msgs in spec_check(m, spec, **kw).values() for msg in msgs]


def spec_check(m: dict[str, Any], spec: dict[str, Any], *, source_fps: float | None = None,
               tolerance_lu: float = 1.0) -> dict[str, list[str]]:
    """Problemas por check (SPEC_CHECKS) de un master medido. Lo usan el render, el QA determinista y el
    check del MCP medallion: los tres miden igual."""
    out: dict[str, list[str]] = {k: [] for k in SPEC_CHECKS}
    w, h = spec["resolution"]
    if (m.get("width"), m.get("height")) != (w, h):
        out["resolution"].append(f"resolución {m.get('width')}x{m.get('height')}, se pide {w}x{h}")
    fps = m.get("fps")
    if fps is not None:
        if not any(abs(fps - float(f)) < 0.02 for f in spec.get("fps", [])):
            out["fps"].append(f"{fps} fps no admitidos ({spec.get('fps')})")
        if source_fps and fps > source_fps + 0.02:
            out["fps"].append(f"{fps} fps por encima de la fuente ({source_fps}): fotogramas inventados")
    if spec.get("codec") and m.get("codec") and m["codec"] != spec["codec"]:
        out["codec"].append(f"códec {m['codec']}, se pide {spec['codec']}")
    if m.get("pix_fmt") and spec.get("codec") == "h264" and m["pix_fmt"] != "yuv420p":
        out["codec"].append(f"pix_fmt {m['pix_fmt']}: las redes esperan yuv420p (8 bit)")
    mbps = m.get("video_mbps")
    if mbps is not None:
        if mbps < float(spec.get("min_bitrate_mbps", 0)) - 0.05:
            out["video_bitrate"].append(f"bitrate {mbps} Mb/s por debajo del mínimo {spec['min_bitrate_mbps']}")
        if spec.get("max_bitrate_mbps") and mbps > float(spec["max_bitrate_mbps"]) + 0.05:
            out["video_bitrate"].append(f"bitrate {mbps} Mb/s por encima del máximo {spec['max_bitrate_mbps']}")
    dur = m.get("duration_s")
    if dur is not None and dur > float(spec.get("max_duration_s", 1e9)):
        out["duration"].append(f"duración {dur} s por encima de {spec['max_duration_s']} s")
    lufs = m.get("loudness_lufs")
    if lufs is not None and spec.get("loudness_lufs") is not None and abs(lufs - spec["loudness_lufs"]) > tolerance_lu:
        out["loudness"].append(f"loudness {lufs} LUFS, se pide {spec['loudness_lufs']} ±{tolerance_lu:g}")
    tp = m.get("true_peak_dbtp")
    if tp is not None and spec.get("true_peak_dbtp") is not None and tp > spec["true_peak_dbtp"]:
        out["true_peak"].append(f"true peak {tp} dBTP por encima de {spec['true_peak_dbtp']}")
    if m.get("black_segments"):
        out["black_frames"].append(f"{len(m['black_segments'])} tramos en negro: {m['black_segments'][:3]}")
    return out
