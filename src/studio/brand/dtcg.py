"""Intercambio con W3C Design Tokens (DTCG, formato 2025.10): `$value`, `$type`, grupos anidados, `$type`
heredado y alias `{grupo.token}`. Acepta también exportaciones de Tokens Studio (`value`/`type` sin `$`).

Correspondencia con el kit:
    color.<rol>                 -> colors[rol]        ($type color)
    font.family.<rol>           -> fonts[rol]         ($type fontFamily)
    font.weight.<rol>           -> (informativo)      ($type fontWeight)
    duration.<clave>            -> motion[clave_ms]   ($type duration, ms)
    number.motion.<clave>       -> motion[clave]
    $extensions["studio.brand"] -> overlay, audio, generation, consistency_anchors, logos, name
Los tokens que no encajan en un rol vuelven en `unmapped` para que una persona los asigne.
"""

from __future__ import annotations

import re
from typing import Any

from studio.brand.model import REQUIRED_COLORS, REQUIRED_FONTS, BrandKit, normalize_hex

ALIAS = re.compile(r"^\{([^{}]+)\}$")
EXT = "studio.brand"
# Nombres habituales en design systems que equivalen a un rol del kit
SYNONYMS: dict[str, tuple[str, ...]] = {
    "accent_tech": ("primary", "brand", "accent", "brand-primary", "primary-500", "accent-1"),
    "accent_local": ("secondary", "highlight", "accent-2", "brand-secondary", "cta", "warning"),
    "text": ("text", "foreground", "fg", "on-surface", "on-background", "text-primary", "white"),
    "muted": ("muted", "text-muted", "subtle", "text-secondary", "gray", "grey", "neutral"),
    "ink": ("ink", "background", "bg", "surface-dark", "black", "base", "dark"),
    "card": ("card", "surface", "panel", "elevated", "surface-1"),
    "ok": ("ok", "success", "positive", "green"),
    "error": ("error", "danger", "negative", "critical", "red"),
    "display": ("display", "headline", "title", "hero"),
    "heading": ("heading", "h1", "header", "subtitle"),
    "body": ("body", "text", "paragraph", "base", "sans"),
    "mono": ("mono", "code", "monospace"),
}


def _normalize_keys(node: Any) -> Any:
    """Tokens Studio marca un token con `value` (y `type`); DTCG, con `$value` / `$type`."""
    if isinstance(node, list):
        return [_normalize_keys(x) for x in node]
    if not isinstance(node, dict):
        return node
    if "value" in node and "$value" not in node:
        return {(f"${k}" if k in ("value", "type", "description") else k): v for k, v in node.items()}
    return {k: _normalize_keys(v) for k, v in node.items()}


def flatten(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{ruta.del.token: {"type", "value", "description"}} con $type heredado y alias resueltos."""
    if not any(k.startswith("$") for k in _iter_keys(doc)):
        doc = _normalize_keys(doc)
    raw: dict[str, dict[str, Any]] = {}

    def walk(node: dict[str, Any], path: list[str], inherited: str | None) -> None:
        typ = node.get("$type", inherited)
        if "$value" in node:
            raw[".".join(path)] = {"type": typ, "value": node["$value"], "description": node.get("$description", "")}
            return
        for k, v in node.items():
            if not k.startswith("$") and isinstance(v, dict):
                walk(v, [*path, k], typ)
    walk(doc, [], None)

    def resolve(value: Any, seen: tuple[str, ...] = ()) -> Any:
        if isinstance(value, str) and (m := ALIAS.match(value.strip())):
            target = m.group(1)
            if target in seen or target not in raw:
                raise ValueError(f"Alias sin resolver o circular: {value}")
            return resolve(raw[target]["value"], (*seen, target))
        return value
    out = {}
    for path, tok in raw.items():
        target = ALIAS.match(tok["value"].strip()) if isinstance(tok["value"], str) else None
        typ = tok["type"] or (raw.get(target.group(1), {}).get("type") if target else None)
        out[path] = {**tok, "type": typ, "value": resolve(tok["value"])}
    return out


def _iter_keys(node: Any):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _iter_keys(v)


def color_hex(value: Any) -> str:
    """DTCG color: "#rrggbb" o {colorSpace: "srgb", components: [r,g,b], hex?}."""
    if isinstance(value, str):
        v = value.strip()
        if m := re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+).*\)", v):
            return "#" + "".join(f"{int(x):02X}" for x in m.groups())
        return normalize_hex(v)
    if isinstance(value, dict):
        if value.get("hex"):
            return normalize_hex(value["hex"])
        comps = value.get("components") or []
        if len(comps) >= 3 and value.get("colorSpace", "srgb") == "srgb":
            return "#" + "".join(f"{round(float(c) * 255):02X}" for c in comps[:3])
    raise ValueError(f"Color no soportado: {value!r}")


def font_family(value: Any) -> str:
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value).split(",")[0].strip().strip("'\"")


def duration_ms(value: Any) -> float:
    if isinstance(value, dict):   # DTCG 2025: {value: 180, unit: "ms"}
        v, unit = float(value.get("value", 0)), value.get("unit", "ms")
        return v * 1000 if unit == "s" else v
    s = str(value).strip()
    if s.endswith("ms"):
        return float(s[:-2])
    if s.endswith("s"):
        return float(s[:-1]) * 1000
    return float(s)


def _slug(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")


def _guess(role: str, candidates: list[str]) -> str | None:
    """Token cuyo último segmento (o ruta) coincide con el rol o un sinónimo."""
    names = (role, role.replace("_", "-"), *SYNONYMS.get(role, ()))
    for name in names:
        for path in candidates:
            last = _slug(path.rsplit(".", 1)[-1])
            if last == name or _slug(path).endswith(name):
                return path
    return None


def from_dtcg(doc: dict[str, Any], mapping: dict[str, str] | None = None) -> dict[str, Any]:
    """Propuesta de kit desde un documento de tokens.

    Devuelve {"kit": {...campos parciales}, "mapping": {rol: ruta}, "unmapped": [{path, type, value}],
    "missing": [roles sin token]}. `mapping` fija rol -> ruta de token (lo elige la persona en la web)."""
    tokens = flatten(doc)
    mapping = dict(mapping or {})
    colors = {p: t for p, t in tokens.items() if t["type"] == "color" or (t["type"] is None and _is_color(t["value"]))}
    families = {p: t for p, t in tokens.items() if t["type"] == "fontFamily"}
    used: set[str] = set()
    kit: dict[str, Any] = {"colors": {}, "fonts": {}, "motion": {}}
    for role in REQUIRED_COLORS:
        free = [p for p in colors if p not in used]
        path = mapping.get(role) or (f"color.{role}" if f"color.{role}" in colors else _guess(role, free))
        if path and path in colors:
            kit["colors"][role] = color_hex(colors[path]["value"])
            mapping[role], _ = path, used.add(path)
    for role in REQUIRED_FONTS:
        free = [p for p in families if p not in used]
        path = mapping.get(role) or (f"font.family.{role}" if f"font.family.{role}" in families else _guess(role, free))
        if path and path in families:
            kit["fonts"][role] = font_family(families[path]["value"])
            mapping[role], _ = path, used.add(path)
    for p, t in tokens.items():
        if t["type"] == "duration":
            key = _slug(p.rsplit(".", 1)[-1]).replace("-", "_")
            kit["motion"][key if key.endswith("_ms") else f"{key}_ms"] = duration_ms(t["value"])
            used.add(p)
        elif p.startswith("number.motion."):
            kit["motion"][p.rsplit(".", 1)[-1]] = float(t["value"])
            used.add(p)
    for p in colors:   # roles extra: colores no asignados con nombre propio (hasta 16)
        if p not in used and len(kit["colors"]) < 24:
            extra = _slug(p).replace("-", "_")[:40]
            try:
                kit["colors"].setdefault(extra, color_hex(colors[p]["value"]))
            except ValueError:
                continue
    ext = (doc.get("$extensions") or {}).get(EXT) or {}
    for k in ("name", "overlay", "audio", "generation", "consistency_anchors", "logos", "description"):
        if k in ext:
            kit[k] = ext[k]
    unmapped = [{"path": p, "type": t["type"], "value": t["value"]} for p, t in tokens.items()
                if p not in used and t["type"] in ("color", "fontFamily", None)]
    missing = [r for r in (*REQUIRED_COLORS, *REQUIRED_FONTS) if r not in kit["colors"] and r not in kit["fonts"]]
    return {"kit": kit, "mapping": mapping, "unmapped": unmapped[:200], "missing": missing,
            "tokens": len(tokens)}


def _is_color(value: Any) -> bool:
    try:
        color_hex(value)
        return True
    except ValueError:
        return False


def to_dtcg(kit: BrandKit) -> dict[str, Any]:
    """El kit como documento DTCG (lo leen Style Dictionary v4, Tokens Studio y los plugins de Figma)."""
    doc: dict[str, Any] = {
        "$description": f"{kit.name} · v{kit.version} · exportado de studio-agents",
        "color": {"$type": "color", **{r: _color_token(r, c) for r, c in kit.colors.items()}},
        "font": {"family": {"$type": "fontFamily", **{r: {"$value": f} for r, f in kit.fonts.items()}}},
    }
    durations = {k.removesuffix("_ms"): {"$value": {"value": v, "unit": "ms"}} for k, v in kit.motion.items()
                 if k.endswith("_ms")}
    if durations:
        doc["duration"] = {"$type": "duration", **durations}
    numbers = {k: {"$value": v} for k, v in kit.motion.items() if not k.endswith("_ms")}
    if numbers:
        doc["number"] = {"$type": "number", "motion": numbers}
    doc["$extensions"] = {EXT: {"name": kit.name, "id": kit.id, "version": kit.version, "overlay": kit.overlay,
                                "audio": kit.audio, "generation": kit.generation,
                                "consistency_anchors": kit.consistency_anchors,
                                "logos": [lg.model_dump() for lg in kit.logos]}}
    return doc


def _color_token(role: str, hex_: str) -> dict[str, str]:
    from studio.brand.model import COLOR_ROLE_HELP
    return {"$value": hex_, **({"$description": COLOR_ROLE_HELP[role]} if role in COLOR_ROLE_HELP else {})}
