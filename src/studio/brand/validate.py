"""Comprobaciones de marca medidas (regla 3): contraste WCAG 2.1 de cada pareja texto/fondo que usa el
grafismo y distancia entre colores de estado para daltonismo (deuteranopía/protanopía simuladas)."""

from __future__ import annotations

from studio.brand.model import BrandKit

# (texto, fondo, mínimo): pares que el grafismo dibuja de verdad. 4.5 = texto normal; 3 = texto grande/iconos.
PAIRS: list[tuple[str, str, float]] = [
    ("text", "ink", 4.5), ("text", "card", 4.5), ("muted", "card", 3.0),
    ("accent_tech", "ink", 3.0), ("accent_local", "ink", 3.0), ("ok", "card", 3.0), ("error", "card", 3.0),
]


def _rgb(hex_: str) -> tuple[float, float, float]:
    h = hex_.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_: str) -> float:
    r, g, b = (_lin(c) for c in _rgb(hex_))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


# Matrices de Viénot et al. (1999) sobre RGB lineal
_SIM = {
    "deuteranopia": ((0.29275, 0.70725, 0.0), (0.29275, 0.70725, 0.0), (-0.02234, 0.02234, 1.0)),
    "protanopia": ((0.11238, 0.88762, 0.0), (0.11238, 0.88762, 0.0), (0.00401, -0.00401, 1.0)),
}


def _simulate(hex_: str, kind: str) -> tuple[float, float, float]:
    r, g, b = (_lin(c) for c in _rgb(hex_))
    m = _SIM[kind]
    return tuple(m[i][0] * r + m[i][1] * g + m[i][2] * b for i in range(3))  # type: ignore[return-value]


def _distance(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5


def check(kit: BrandKit) -> dict:
    """{"contrast": [...], "colorblind": [...], "warnings": [...]}. Avisa; no bloquea (lo decide una persona)."""
    rows, warnings = [], []
    for fg, bg, minimum in PAIRS:
        if fg in kit.colors and bg in kit.colors:
            ratio = contrast(kit.colors[fg], kit.colors[bg])
            ok = ratio >= minimum
            rows.append({"fg": fg, "bg": bg, "ratio": ratio, "min": minimum, "ok": ok})
            if not ok:
                warnings.append(f"{fg} sobre {bg}: contraste {ratio}:1 (mínimo {minimum}:1)")
    cb = []
    for kind in _SIM:
        d = _distance(_simulate(kit.colors["ok"], kind), _simulate(kit.colors["error"], kind))
        ok = d >= 0.15
        cb.append({"simulation": kind, "pair": ["ok", "error"], "distance": round(d, 3), "ok": ok})
        if not ok:
            warnings.append(f"ok y error casi iguales con {kind}: acompaña el color con icono o texto")
    return {"contrast": rows, "colorblind": cb, "warnings": warnings}
