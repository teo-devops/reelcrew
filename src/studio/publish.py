"""Paquete de publicación de un entregable (fase 5): variantes por red, guía de subida y copy.

Cada variante se re-compone desde la MISMA receta que el master (base + overlays + look, en
`master_vN.recipe.json`, que escribe render.master): una sola compresión por fichero, nunca un master
recomprimido. Se mide con `spec_check` y queda en `publish.json`, que es lo que ve quien publica.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from studio.platforms import platform_spec, publish_guide, publish_variants, spec_problems


def next_master_path(master_path: str, deliverable_dir: str = "") -> str:
    """master_v3.mp4 -> master_v4.mp4 (mismo directorio). Sin master previo: {deliverable_dir}/master_v1.mp4."""
    import re

    if not master_path:
        return f"{deliverable_dir.rstrip('/')}/master_v1.mp4"
    p = PurePosixPath(master_path)
    m = re.search(r"_v(\d+)$", p.stem)
    n = int(m.group(1)) + 1 if m else 2
    stem = p.stem[: m.start()] if m else p.stem
    return str(p.with_name(f"{stem}_v{n}.mp4"))


def recipe_path(master_path: str) -> str:
    p = PurePosixPath(master_path)
    return str(p.with_name(f"{p.stem}.recipe.json"))


def publish_dir(master_path: str) -> str:
    """silver/{campaña}/{video}/{entregable}/publish: junto al master del entregable."""
    return str(PurePosixPath(master_path).parent / "publish")


def variant_file(variant: dict[str, Any]) -> str:
    ext = platform_spec(variant["profile"]).get("container", "mp4")
    return f"{variant['id']}.{ext}"


def skip_reason(variant: dict[str, Any], source_width: int) -> str:
    """Por qué no se fabrica una variante (vacío = se fabrica)."""
    need = int(platform_spec(variant["profile"]).get("requires_source_px", 0))
    if need and source_width < need:
        return f"la base mide {source_width} px de ancho; esta variante pide {need}"
    return ""


def package_manifest(platform: str, rows: list[dict[str, Any]], *, copy: dict[str, Any] | None = None,
                     captions: str = "") -> dict[str, Any]:
    """publish.json: tabla de variantes (medidas reales), la recomendada y por qué, guía de subida y copy."""
    ok = [r for r in rows if r.get("path")]
    recommended = next((r["id"] for r in ok if r.get("recommended") and not r.get("problems")),
                       next((r["id"] for r in ok if not r.get("problems")), ""))
    spec = platform_spec(platform)
    return {"platform": platform, "network": (spec.get("publish") or {}).get("network", platform),
            "recommended": recommended, "variants": rows, "guide": publish_guide(platform),
            "copy": copy or {}, "captions": captions}


def measure_row(variant: dict[str, Any], m: dict[str, Any], path: str, size_bytes: int) -> dict[str, Any]:
    spec = platform_spec(variant["profile"])
    return {"id": variant["id"], "label": variant.get("label") or variant["id"], "profile": variant["profile"],
            "recommended": bool(variant.get("recommended")),
            "optional": bool(variant.get("optional")), "why": variant.get("why", ""), "path": path,
            "width": m["width"], "height": m["height"], "fps": m["fps"], "codec": m["codec"],
            "video_mbps": m["video_mbps"], "duration_s": m["duration_s"],
            "loudness_lufs": m.get("loudness_lufs"), "true_peak_dbtp": m.get("true_peak_dbtp"),
            "size_mb": round(size_bytes / 1e6, 1),
            "problems": spec_problems(m, spec, source_fps=m.get("source_fps"))}


__all__ = ["measure_row", "next_master_path", "package_manifest", "publish_dir", "publish_variants", "recipe_path",
           "skip_reason", "variant_file"]
