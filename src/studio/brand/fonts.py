"""Tipografías de Google Fonts con licencia libre comprobada (OFL o Apache-2.0).

La licencia sale del repositorio público google/fonts (carpeta ofl/ o apache/); los ficheros, de la API css2
(TTF). Se guardan con su licencia y su origen en el kit: el render los usa sin depender de la imagen.
"""

from __future__ import annotations

import re
from pathlib import Path

from studio.brand.fetch import FetchError, safe_fetch

LICENSE_DIRS = {"ofl": "OFL-1.1", "apache": "Apache-2.0", "ufl": "UFL-1.0"}
ACCEPTED = {"OFL-1.1", "Apache-2.0"}
CSS2 = "https://fonts.googleapis.com/css2?family={family}:wght@{weights}&display=swap"
RAW = "https://raw.githubusercontent.com/google/fonts/main/{dir}/{slug}/METADATA.pb"


def _slug(family: str) -> str:
    return re.sub(r"[^a-z0-9]", "", family.lower())


def license_of(family: str) -> str:
    """Licencia de una familia de Google Fonts ('' si no está en el catálogo)."""
    for d, lic in LICENSE_DIRS.items():
        try:
            safe_fetch(RAW.format(dir=d, slug=_slug(family)), max_bytes=64 * 1024)
            return lic
        except FetchError:
            continue
    return ""


def download(family: str, weights: list[int], dest: Path) -> list[dict]:
    """Descarga los pesos pedidos (TTF). Devuelve [{family, weight, style, file, license, source}]."""
    family = family.strip()
    if not re.fullmatch(r"[A-Za-z0-9 ]{2,60}", family):
        raise ValueError("Nombre de familia inválido")
    lic = license_of(family)
    if lic not in ACCEPTED:
        raise ValueError(f"'{family}' no está en Google Fonts con licencia OFL/Apache ({lic or 'no encontrada'})")
    weights = sorted({int(w) for w in weights if 100 <= int(w) <= 900}) or [400]
    css = safe_fetch(CSS2.format(family=family.replace(" ", "+"), weights=";".join(map(str, weights))),
                     max_bytes=256 * 1024, accept=("text/css",)).text()
    out = []
    dest.mkdir(parents=True, exist_ok=True)
    for block in re.findall(r"@font-face\s*{([^}]*)}", css):
        w = re.search(r"font-weight:\s*(\d+)", block)
        st = re.search(r"font-style:\s*(\w+)", block)
        src = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", block)
        if not (w and src):
            continue
        weight, style = int(w.group(1)), st.group(1) if st else "normal"
        ext = src.group(1).rsplit(".", 1)[-1].split("?")[0][:5] or "ttf"
        name = f"{_slug(family)}-{weight}{'-italic' if style == 'italic' else ''}.{ext}"
        if any(f["file"] == name for f in out):
            continue
        data = safe_fetch(src.group(1), max_bytes=5 * 1024 * 1024).content
        (dest / name).write_bytes(data)
        out.append({"family": family, "weight": weight, "style": style, "file": name, "license": lic,
                    "source": "google"})
    if not out:
        raise ValueError(f"Google Fonts no devolvió ficheros para '{family}' ({weights})")
    return out
