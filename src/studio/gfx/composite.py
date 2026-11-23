"""Master de un entregable `overlay_on_base`: base intacta + overlays con alfa, UNA compresión.

La base no se recorta ni se reencuadra: solo se escala al lienzo de la plataforma (lanczos) si su
resolución difiere. El audio de la base se normaliza al loudness de la plataforma (true peak incluido).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any


def probe(path: Path) -> dict[str, Any]:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _fps(stream: dict[str, Any]) -> float:
    n, d = stream.get("r_frame_rate", "30/1").split("/")
    return float(n) / float(d or 1)


def compose_master(base: Path, overlays: list[dict[str, Any]], spec: dict[str, Any], out: Path,
                   crf: int = 14) -> dict[str, Any]:
    """overlays: [{"file": Path, "start": s}] en orden de apilado (el último queda encima)."""
    w, h = spec["resolution"]
    info = probe(base)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    base_fps = _fps(v)
    fps = min(spec.get("fps", [30]), key=lambda f: abs(f - base_fps))
    inputs = ["-i", str(base)]
    for o in overlays:
        f = Path(o["file"])
        dec = ["-c:v", "libvpx-vp9"] if f.suffix == ".webm" else []     # decodificador VP9 con alfa
        inputs += ["-itsoffset", f"{float(o.get('start', 0)):.3f}", *dec, "-i", str(f)]
    chain = [f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},"
             f"fps={fps},format=yuv444p[v0]"]
    for i in range(len(overlays)):
        chain.append(f"[{i + 1}:v]fps={fps},scale={w}:{h},format=rgba[o{i}]")
        chain.append(f"[v{i}][o{i}]overlay=0:0:eof_action=pass:format=auto[v{i + 1}]")
    chain.append(f"[v{len(overlays)}]format=yuv420p[vout]")
    maxrate = int(spec.get("max_bitrate_mbps", 20))
    venc = ["-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", str(crf),
            "-maxrate", f"{maxrate}M", "-bufsize", f"{maxrate * 2}M", "-pix_fmt", "yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    amap, aenc = [], ["-an"]
    if has_audio:
        lufs, tp = spec.get("loudness_lufs", -14), spec.get("true_peak_dbtp", -1)
        # margen 0.5 dB: el AAC añade picos inter-muestra (medido: TP=-1 -> -0.8 dBTP)
        chain.append(f"[0:a]loudnorm=I={lufs}:TP={tp - 0.5}:LRA=11,aresample=48000[aout]")
        amap, aenc = ["-map", "[aout]"], ["-c:a", "aac", "-b:a", "256k", "-ar", "48000"]
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chain),
                    "-map", "[vout]", *amap, *venc, *aenc, "-t", info["format"]["duration"],
                    "-movflags", "+faststart", str(out)], check=True)
    return measure(out, base_duration=float(info["format"]["duration"]))


def measure(path: Path, base_duration: float | None = None) -> dict[str, Any]:
    info = probe(path)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    dur = float(info["format"]["duration"])
    vbr = int(v.get("bit_rate") or info["format"]["bit_rate"]) / 1e6
    m: dict[str, Any] = {"width": v["width"], "height": v["height"], "fps": round(_fps(v), 3),
                         "codec": v["codec_name"], "pix_fmt": v["pix_fmt"], "duration_s": round(dur, 3),
                         "video_mbps": round(vbr, 2)}
    if base_duration is not None:
        m["base_duration_s"] = round(base_duration, 3)
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-filter_complex",
                          "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    i_ = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    p_ = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    if i_:
        m["loudness_lufs"] = float(i_[-1])
    if p_:
        m["true_peak_dbtp"] = float(p_[-1])
    return m
