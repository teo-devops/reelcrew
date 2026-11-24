"""Importar una marca desde una URL pública: un tokens.json (DTCG/Tokens Studio) o una web.

De una web se extraen candidatos, nunca una marca "inventada": theme-color, variables CSS con color, familias
tipográficas (font-family y enlaces de Google Fonts) y logos declarados (icono svg, apple-touch-icon, og:image).
La persona asigna los roles en la web antes de guardar.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any
from urllib.parse import urljoin

from studio.brand.fetch import FetchError, safe_fetch

HEXRE = r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b"


def _css_tokens(css: str, colors: Counter, families: Counter, named: dict[str, str]) -> None:
    for name, value in re.findall(r"--([\w-]+)\s*:\s*([^;}{]+)", css):
        if m := re.fullmatch(rf"\s*({HEXRE})\s*", value):
            named.setdefault(name.lower(), m.group(1))
    for hex_ in re.findall(HEXRE, css):
        colors[hex_.upper()] += 1
    for fam in re.findall(r"font-family\s*:\s*([^;}{]+)", css):
        first = fam.split(",")[0].strip().strip("'\"")
        if first and not first.startswith("var(") and first.lower() not in ("inherit", "initial", "sans-serif",
                                                                              "serif", "monospace", "system-ui"):
            families[first] += 1


def from_url(url: str) -> dict[str, Any]:
    """{"kind": "tokens", "doc": {...}} o {"kind": "page", "doc": DTCG de candidatos, "logos": [...], ...}."""
    page = safe_fetch(url, max_bytes=3 * 1024 * 1024, accept=("application/json", "text/html", "text/plain",
                                                              "text/css", "application/octet-stream"))
    if page.content_type in ("application/json", "text/plain", "application/octet-stream") or url.endswith(".json"):
        try:
            return {"kind": "tokens", "doc": json.loads(page.content), "url": page.url}
        except json.JSONDecodeError as e:
            if page.content_type != "text/plain":
                raise FetchError(f"{url} no es un JSON de tokens válido: {e}") from e
    html = page.text()
    colors: Counter = Counter()
    families: Counter = Counter()
    named: dict[str, str] = {}
    for theme in re.findall(r'<meta[^>]+name=["\']theme-color["\'][^>]+content=["\']([^"\']+)', html, re.I):
        named.setdefault("theme-color", theme)
    for css in re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I):
        _css_tokens(css, colors, families, named)
    sheets = re.findall(r'<link[^>]+rel=["\']stylesheet["\'][^>]*href=["\']([^"\']+)', html, re.I)[:4]
    for href in sheets:
        try:
            _css_tokens(safe_fetch(urljoin(page.url, href), max_bytes=1024 * 1024).text(), colors, families, named)
        except FetchError:
            continue
    for fam in re.findall(r"fonts\.googleapis\.com/css2?\?family=([^&\"':]+)", html):
        families[fam.replace("+", " ")] += 5
    logos = []
    for pattern in (r'<link[^>]+rel=["\'][^"\']*icon[^"\']*["\'][^>]*href=["\']([^"\']+\.svg)',
                    r'<link[^>]+rel=["\']apple-touch-icon["\'][^>]*href=["\']([^"\']+)',
                    r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)'):
        logos += [urljoin(page.url, u) for u in re.findall(pattern, html, re.I)]
    doc: dict[str, Any] = {"color": {"$type": "color"}, "font": {"family": {"$type": "fontFamily"}}}
    for name, hex_ in list(named.items())[:40]:
        doc["color"][re.sub(r"[^a-z0-9-]", "-", name)] = {"$value": hex_}
    for i, (hex_, _) in enumerate(colors.most_common(12), 1):
        if hex_ not in {v.upper() for v in named.values()}:
            doc["color"][f"frecuente-{i}"] = {"$value": hex_}
    for i, (fam, _) in enumerate(families.most_common(6), 1):
        doc["font"]["family"][re.sub(r"[^a-z0-9-]", "-", fam.lower()) or f"familia-{i}"] = {"$value": fam}
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    return {"kind": "page", "doc": doc, "url": page.url, "logos": list(dict.fromkeys(logos))[:6],
            "name": (title.group(1).strip()[:80] if title else "")}
