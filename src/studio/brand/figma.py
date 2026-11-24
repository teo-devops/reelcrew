"""Variables de Figma -> documento DTCG (después pasa por dtcg.from_dtcg y el mapeo de roles).

Entradas admitidas:
- La respuesta de la REST `GET /v1/files/{key}/variables/local` (plan Enterprise de Figma).
- Un JSON exportado por plugins de variables o por Tokens Studio (ya es DTCG o casi: se pasa tal cual).
"""

from __future__ import annotations

import json
import re
from typing import Any

from studio.brand.fetch import safe_fetch

API = "https://api.figma.com/v1/files/{key}/variables/local"


def _rgb(v: dict[str, float]) -> str:
    return "#" + "".join(f"{round(float(v[c]) * 255):02X}" for c in ("r", "g", "b"))


def variables_to_dtcg(payload: dict[str, Any]) -> dict[str, Any]:
    """Respuesta de /variables/local -> DTCG. Usa el modo por defecto de cada colección; resuelve alias."""
    meta = payload.get("meta", payload)
    variables: dict[str, Any] = meta.get("variables", {})
    collections: dict[str, Any] = meta.get("variableCollections", {})

    def value_of(var: dict[str, Any], seen: tuple[str, ...] = ()) -> Any:
        coll = collections.get(var.get("variableCollectionId", ""), {})
        modes = var.get("valuesByMode", {})
        raw = modes.get(coll.get("defaultModeId", ""), next(iter(modes.values()), None))
        if isinstance(raw, dict) and raw.get("type") == "VARIABLE_ALIAS":
            target = variables.get(raw.get("id", ""))
            if target is None or raw["id"] in seen:
                return None
            return value_of(target, (*seen, raw["id"]))
        return raw

    doc: dict[str, Any] = {}
    for var in variables.values():
        if var.get("remote") or var.get("hiddenFromPublishing"):
            continue
        rtype, value = var.get("resolvedType"), value_of(var)
        if value is None:
            continue
        path = [re.sub(r"\s+", "-", p.strip().lower()) for p in var.get("name", "").split("/") if p.strip()]
        if not path:
            continue
        if rtype == "COLOR" and isinstance(value, dict):
            token = {"$type": "color", "$value": _rgb(value)}
        elif rtype == "STRING" and any(w in path[0] for w in ("font", "type", "typography")):
            token = {"$type": "fontFamily", "$value": str(value)}
        elif rtype == "FLOAT" and any(w in "/".join(path) for w in ("duration", "motion")):
            token = {"$type": "duration", "$value": {"value": float(value), "unit": "ms"}}
        else:
            continue
        node = doc
        for p in path[:-1]:
            node = node.setdefault(p, {})
        node[path[-1]] = {**token, **({"$description": d} if (d := var.get("description")) else {})}
    return doc


def fetch_variables(file_key: str, token: str) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9]{10,64}", file_key):
        raise ValueError("Clave de fichero de Figma inválida (la parte de la URL tras /design/ o /file/)")
    if not token:
        raise ValueError("Falta el token de Figma (STUDIO_FIGMA_TOKEN o el que pegues al importar)")
    got = safe_fetch(API.format(key=file_key), max_bytes=10 * 1024 * 1024, accept=("application/json",),
                     headers={"X-Figma-Token": token})
    return json.loads(got.content)


def file_key_from(url_or_key: str) -> str:
    m = re.search(r"figma\.com/(?:design|file)/([A-Za-z0-9]+)", url_or_key)
    return m.group(1) if m else url_or_key.strip()
