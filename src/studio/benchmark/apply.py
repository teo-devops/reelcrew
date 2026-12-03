"""Aplicar un estilo de referencia a una campaña (ADR-0012): style.json -> parámetros concretos.

Puro y determinista. Lo que se copia es la ESTRUCTURA del estilo (dónde y cómo van los subtítulos, ritmo,
punch-ins, animación); lo que manda nuestra plataforma no se negocia: las safe zones de NUESTRA red y, si la
marca manda en color, los colores del kit.
"""

from __future__ import annotations

from typing import Any

from studio.platforms import safe_zone_px


def _sub(m: dict[str, Any]) -> dict[str, Any]:
    return ((m.get("text") or {}).get("subtitles") or {}) if isinstance(m, dict) else {}


def style_to_params(style: dict[str, Any], spec: dict[str, Any], *, brand_colors: bool = True) -> dict[str, Any]:
    m, p = style.get("measured") or {}, style.get("interpreted") or {}     # interpreted None: solo lo medido
    W, H = spec["resolution"]
    zone = safe_zone_px(spec)
    sub = _sub(m)
    out: dict[str, Any] = {"ref_id": style.get("ref_id", ""), "captions": {}, "edit": {}, "criteria": [],
                           "adjusted": []}
    if sub.get("count"):
        fs = round(min(max(float(sub.get("text_height") or 0.03) * H * 1.1, W * 0.04), W * 0.09))
        y = float(sub.get("band_y") or 0.7) * H
        lo, hi = zone.get("top_px", 0) + fs, H - zone.get("bottom_px", 0) - round(fs * 0.9)
        if not lo <= y <= hi:
            out["adjusted"].append(f"subtítulo de la referencia a y={y:.0f}px: dentro de la zona que tapa la "
                                   f"interfaz de la red; se lleva a {min(max(y, lo), hi):.0f}px")
        caps = {"y": round(min(max(y, lo), hi)), "font_size": fs,
                "uppercase": float(sub.get("uppercase") or 0) >= 0.6,
                "words_per_hit": int(min(max(round(float(sub.get("words_per_hit") or 3)), 1), 5)),
                "animation": p.get("caption_animation") or "pop",
                "highlight": p.get("caption_highlight") or "", "background": p.get("caption_background") or "outline"}
        if not brand_colors and sub.get("colors"):
            caps["colors"] = list(sub["colors"])[:3]
        out["captions"] = caps
        out["criteria"].append(f"subtítulos {'en mayúsculas, ' if caps['uppercase'] else ''}"
                               f"{caps['words_per_hit']} palabras por golpe, animación {caps['animation']}")
    r, mv = m.get("rhythm") or {}, m.get("motion") or {}
    if r.get("asl_s"):
        out["edit"] = {"target_asl_s": r["asl_s"], "hook_cuts": r.get("hook_cuts", 0),
                       "punch_ins_per_min": mv.get("punch_ins_per_min", 0)}
        out["criteria"].append(f"ritmo: plano medio ≈ {r['asl_s']} s (±25 %), {r.get('hook_cuts', 0)} cortes en los "
                               f"3 primeros s, ~{mv.get('punch_ins_per_min', 0)} punch-ins por minuto")
    if p.get("hook_pattern"):
        out["criteria"].append(f"hook: {p['hook_pattern']}")
    if p.get("structure"):
        out["structure"] = list(p["structure"])
    return out


# Tolerancias de conformidad (QA style_match): avisan con cifras, no bloquean (el estilo es una guía)
TOLERANCE = {"asl_s": 0.25, "band_y": 0.05, "words_per_hit": 1.0, "wpm": 0.15, "punch_ins_per_min": 0.5}


def conformance(ours: dict[str, Any], ref: dict[str, Any]) -> list[str]:
    """Desvíos medidos de nuestro master frente a la referencia (vacío = dentro de tolerancia)."""
    out: list[str] = []
    ra, rb = (ours.get("rhythm") or {}).get("asl_s"), (ref.get("rhythm") or {}).get("asl_s")
    if ra and rb and abs(ra - rb) / rb > TOLERANCE["asl_s"]:
        out.append(f"plano medio {ra} s frente a {rb} s de la referencia ({'más lento' if ra > rb else 'más rápido'})")
    sa, sb = _sub(ours), _sub(ref)
    if sa.get("count") and sb.get("count"):
        if abs(float(sa["band_y"]) - float(sb["band_y"])) > TOLERANCE["band_y"]:
            out.append(f"banda del subtítulo al {float(sa['band_y']):.0%} del alto frente al {float(sb['band_y']):.0%} "
                       "(puede subir a propósito para no quedar bajo la interfaz de la red)")
        if abs(float(sa["words_per_hit"]) - float(sb["words_per_hit"])) > TOLERANCE["words_per_hit"]:
            out.append(f"{sa['words_per_hit']} palabras por golpe frente a {sb['words_per_hit']}")
    elif sb.get("count") and not sa.get("count"):
        out.append("la referencia lleva subtítulos y nuestro master no")
    wa, wb = (ours.get("speech") or {}).get("wpm"), (ref.get("speech") or {}).get("wpm")
    if wa and wb and abs(wa - wb) / wb > TOLERANCE["wpm"]:
        out.append(f"{round(wa)} palabras por minuto frente a {round(wb)}")
    pa, pb = (ours.get("motion") or {}).get("punch_ins_per_min"), (ref.get("motion") or {}).get("punch_ins_per_min")
    if pb and (pa or 0) < pb * TOLERANCE["punch_ins_per_min"]:
        out.append(f"{pa or 0} punch-ins por minuto frente a {pb}")
    return out
