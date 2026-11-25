"""Operaciones deterministas de media (sin LLM): probe, checksum, proxies, loudness.

Regla de oro: lo que puede hacerse de forma determinista NO lo hace un agente.
Los agentes deciden; ffmpeg ejecuta.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any


def sha256(path: Path, chunk: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def probe(path: Path) -> dict[str, Any]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)


def make_proxy(src: Path, dst: Path, height: int = 1080) -> Path:
    """Proxy H.264 ligero para que los agentes 'vean' el material sin tocar el original."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-vf", f"scale=-2:{height}", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", str(dst)],
        check=True, capture_output=True,
    )
    return dst


def extract_audio(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(dst)],
                   check=True, capture_output=True)
    return dst


def contact_sheet(src: Path, dst: Path, every_s: float = 2.0, cols: int = 6, tile_px: int = 256) -> Path:
    """Hoja de contactos: permite a un agente multimodal revisar un clip con una sola imagen.
    Cada miniatura cabe en tile_px x tile_px (vertical u horizontal): la hoja queda por debajo del tamaño al
    que Claude reduce las imágenes (~1568 px) y pesa poco (un vertical a 320 px de ancho daba 1920x3408 y
    ~370 KB, que en base64 desbordaba el mensaje del agente)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(src), "-vf",
         f"fps=1/{every_s},scale={tile_px}:{tile_px}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
         f"tile={cols}x{cols}", "-frames:v", "1", "-q:v", "4", str(dst)],
        check=True, capture_output=True,
    )
    return dst


_LUFS = re.compile(r"I:\s+(-?\d+(?:\.\d+)?) LUFS")
_TP = re.compile(r"Peak:\s+(-?\d+(?:\.\d+)?) dBFS")


def loudness(path: Path) -> dict[str, float | None]:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-filter_complex",
         "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    log = proc.stderr
    i = _LUFS.findall(log)
    tp = _TP.findall(log)
    return {"integrated_lufs": float(i[-1]) if i else None, "true_peak_dbtp": float(tp[-1]) if tp else None}
