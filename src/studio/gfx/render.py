"""Render de overlays reelkit (RGBA con alfa) y hojas de contacto sobre el vídeo base.

El overlay se dibuja directamente a 1080x1920 (vectorial, sin reescalar) y se codifica sin pérdidas:
  mov  -> QuickTime Animation (qtrle, ARGB): lo lee la NLE con alfa; ~3 Mb/s en grafismo plano
  webm -> VP9 con alfa: ligero, para previsualizar en web
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from studio.gfx import scene as sc
from studio.gfx.brand import load_brand
from studio.gfx.templates import panels_module

W, H = sc.W, sc.H
FORMATS = {
    "mov": ["-c:v", "qtrle", "-pix_fmt", "argb"],
    "webm": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "24", "-row-mt", "1",
             "-deadline", "good", "-cpu-used", "4"],
}


def build_scene(plan: dict[str, Any]) -> sc.Scene:
    """Escena lista para dibujar: plantilla + brand kit + geometría de la tarjeta."""
    params = plan["params"]
    brand = load_brand(params.get("brand", "colombianizando"))
    mod = panels_module(plan["template"])
    for k, v in sc.apply_brand(brand).items():   # los paneles importaron la paleta con `import *`
        setattr(mod, k, v)
    ov = {**brand.get("overlay", {}), **params.get("overlay", {})}
    sc.OVERLAY = True
    sc.OV_K, sc.OV_TOP = float(ov.get("k", 0.62)), float(ov.get("top", 182))
    return sc.Scene(plan["timeline"], params, mod.PANELS)


def frame_rgba(scene: sc.Scene, t: float) -> np.ndarray:
    """Fotograma del overlay como BGRA con alfa NO premultiplicado (lo que esperan los códecs)."""
    surf = scene.draw(t)
    a = np.ndarray((H, W, 4), np.uint8, surf.get_data()).copy()       # cairo: BGRA premultiplicado
    alpha = a[..., 3:4].astype(np.uint16)
    nz = alpha[..., 0] > 0
    a[..., :3][nz] = np.minimum(255, (a[..., :3][nz].astype(np.uint16) * 255 + alpha[nz] // 2) // alpha[nz])
    return a


def over_premultiplied(base_bgr: np.ndarray, scene: sc.Scene, t: float) -> np.ndarray:
    surf = scene.draw(t)
    a = np.ndarray((H, W, 4), np.uint8, surf.get_data())
    al = a[..., 3:4].astype(np.uint16)
    return (base_bgr.astype(np.uint16) * (255 - al) // 255 + a[..., :3]).clip(0, 255).astype(np.uint8)


def render_overlay(plan: dict[str, Any], out: Path, fmt: str = "mov", fps: int = 30,
                   heartbeat: Any = None) -> Path:
    if fmt not in FORMATS:
        raise ValueError(f"formato '{fmt}' no soportado: {sorted(FORMATS)}")
    scene = build_scene(plan)
    total = int(round(plan["timeline"]["duration"] * fps))
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra",
                            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", *FORMATS[fmt], str(out)],
                           stdin=subprocess.PIPE)
    assert enc.stdin is not None
    for i in range(total):
        enc.stdin.write(frame_rgba(scene, i / fps).tobytes())
        if heartbeat and i % 300 == 0:
            heartbeat(f"{i}/{total}")
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("ffmpeg falló codificando el overlay")
    return out


def base_frame(base: Path, t: float) -> np.ndarray:
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(base), "-frames:v", "1",
                          "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    if len(raw) < W * H * 3:
        return np.zeros((H, W, 3), np.uint8)
    return np.frombuffer(raw, np.uint8).reshape(H, W, 3)


def contact_sheet(plan: dict[str, Any], base: Path, times: list[float], out: Path, cols: int = 6) -> Path:
    """Un fotograma por tiempo con el overlay compuesto sobre la base: lo que se revisa en el gate."""
    from PIL import Image, ImageDraw
    scene = build_scene(plan)
    tiles = []
    for t in times:
        fr = over_premultiplied(base_frame(base, t), scene, t)
        im = Image.fromarray(fr[..., ::-1]).resize((360, 640))
        ImageDraw.Draw(im).text((8, 8), f"{t:.1f}s", fill=(255, 210, 60))
        tiles.append(im)
    cols = min(cols, len(tiles)); rows = (len(tiles) + cols - 1) // cols  # noqa: E702
    sheet = Image.new("RGB", (360 * cols, 640 * rows))
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % cols) * 360, (i // cols) * 640))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
