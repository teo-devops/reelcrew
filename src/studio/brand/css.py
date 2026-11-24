"""brand.css: el kit como variables CSS para el grafismo HTML (HyperFrames) y la vista previa de la web.

    :root { --brand-color-<rol>; --brand-font-<rol>; --brand-motion-<clave>; }
    @font-face por cada tipografía del kit (ficheros en fonts/, junto al CSS)

Las plantillas HTML usan solo var(--brand-*): cambiar de kit no toca la plantilla.
"""

from __future__ import annotations

import re

from studio.brand.model import BrandKit


def _ident(s: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", s.lower().replace("_", "-")).strip("-")


def brand_css(kit: BrandKit, font_url: str = "fonts/{file}") -> str:
    lines = [f"/* {kit.name} · {kit.id} v{kit.version} · generado por studio-agents */"]
    for f in kit.font_files:
        if not f.file:
            continue
        fmt = {"woff2": "woff2", "woff": "woff", "otf": "opentype"}.get(f.file.rsplit(".", 1)[-1], "truetype")
        lines.append(f'@font-face {{ font-family: "{f.family}"; font-weight: {f.weight}; font-style: {f.style}; '
                     f'src: url("{font_url.format(file=f.file)}") format("{fmt}"); font-display: block; }}')
    lines.append(":root {")
    for role, hex_ in kit.colors.items():
        lines.append(f"  --brand-color-{_ident(role)}: {hex_};")
    for role, family in kit.fonts.items():
        generic = "monospace" if role == "mono" else "sans-serif"
        lines.append(f'  --brand-font-{_ident(role)}: "{family}", {generic};')
    for key, value in kit.motion.items():
        unit = "ms" if key.endswith("_ms") else "px" if key.endswith("_px") else "s" if key.endswith("_s") else ""
        lines.append(f"  --brand-motion-{_ident(re.sub(r'_(ms|px|s)$', '', key))}: {value:g}{unit};")
    lines.append("}")
    return "\n".join(lines) + "\n"
