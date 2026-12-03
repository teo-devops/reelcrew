"""Master sin NLE (render.master · ffmpeg): base + overlays con alfa, UNA compresión (perfil de entrega de
config/platforms.yaml: resolución, fps de la fuente, bitrate objetivo; HDR -> SDR).

- `overlay_on_base`: la base es el vídeo montado que se subió; no se recorta ni se reencuadra (solo se
  escala al lienzo de la plataforma con lanczos si su resolución difiere) y no lleva `look`.
- Acabado sin NLE (ADR-0009): la base es el intermedio de `timeline.conform` (ffmpeg) y puede llevar un
  `look` de color: {"lut": fichero .cube} y/o {"eq": {contrast, saturation, gamma, brightness}}.
El audio se normaliza al loudness de la plataforma en dos pasadas (true peak incluido).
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


HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}     # PQ (HDR10 / Dolby Vision) y HLG (iPhone)


def is_hdr(stream: dict[str, Any]) -> bool:
    return stream.get("color_transfer") in HDR_TRANSFERS


def sdr_filter(stream: dict[str, Any]) -> str:
    """Tone-map de HDR (PQ/HLG, BT.2020) a SDR Rec.709; vacío si la fuente ya es SDR. Va ANTES de escalar.
    Las redes reproducen SDR de forma fiable; un HDR mal etiquetado sale lavado o quemado."""
    if not is_hdr(stream):
        return ""
    return ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv")


EQ_LIMITS = {"contrast": (0.5, 2.0), "saturation": (0.0, 3.0), "gamma": (0.5, 2.0), "brightness": (-0.3, 0.3)}
# colorbalance: r/g/b × s(sombras)/m(medios)/h(altas), en [-1, 1]; aquí acotado a correcciones suaves
BALANCE_KEYS = {f"{c}{z}" for c in "rgb" for z in "smh"}
BALANCE_LIMIT = 0.3
# huesaturation: ajuste SELECTIVO por familia de color (r y g c b m = rojo, amarillo, verde, cian, azul, magenta)
SELECTIVE_COLORS = set("rygcbm")
SELECTIVE_LIMITS = {"saturation": (-1.0, 0.5), "hue": (-30.0, 30.0), "lightness": (-0.3, 0.3)}


def _clamp(v: Any, lo: float, hi: float) -> float:
    return min(max(float(v), lo), hi)


def look_filter(look: dict[str, Any] | None) -> str:
    """Filtro de color del look, en este orden: `lut` (fichero local ya descargado), `selective` (huesaturation
    solo sobre unas familias de color: p. ej. bajar el neón magenta sin tocar la piel), `balance` (colorbalance
    por sombras/medios/altas, conserva luminancia) y `eq` (global). Todo acotado a rangos sensatos.
    `selective` va ANTES que `balance`: al revés, el balance empuja colores vecinos (una gorra burdeos) a la
    familia elegida y el selectivo los desatura a manchas grises."""
    if not look:
        return ""
    parts: list[str] = []
    if look.get("lut"):
        lut = str(look["lut"]).replace("\\", "/").replace(":", "\\:").replace("'", "")
        parts.append(f"lut3d=file='{lut}'")
    for sel in look.get("selective") or []:
        colors = "".join(ch for ch in str(sel.get("colors", "")) if ch in SELECTIVE_COLORS)
        if not colors:
            continue
        opts = {k: _clamp(sel[k], *SELECTIVE_LIMITS[k]) for k in SELECTIVE_LIMITS if k in sel}
        if opts:
            parts.append(f"huesaturation=colors={'+'.join(colors)}:"
                         + ":".join(f"{k}={v:g}" for k, v in opts.items()))
    bal = {k: _clamp(v, -BALANCE_LIMIT, BALANCE_LIMIT) for k, v in (look.get("balance") or {}).items()
           if k in BALANCE_KEYS}
    if bal:
        parts.append("colorbalance=" + ":".join(f"{k}={v:g}" for k, v in sorted(bal.items())) + ":pl=1")
    eq = {k: float(v) for k, v in (look.get("eq") or {}).items() if k in EQ_LIMITS}
    if eq:
        clamped = {k: min(max(v, EQ_LIMITS[k][0]), EQ_LIMITS[k][1]) for k, v in eq.items()}
        parts.append("eq=" + ":".join(f"{k}={v:g}" for k, v in clamped.items()))
    return ",".join(parts)


def loudnorm_filter(path: Path, lufs: float, tp: float) -> str:
    """loudnorm en dos pasadas: mide y aplica en lineal (más fiel que una sola pasada).
    Si la medida falla (p.ej. silencio absoluto), cae a una pasada."""
    target = f"I={lufs}:TP={tp}:LRA=11"
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-af",
                          f"loudnorm={target}:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    try:
        m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
        if float(m["input_i"]) < -70:        # silencio: no hay nada que medir
            raise ValueError
        return (f"loudnorm={target}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
                "linear=true")
    except (ValueError, KeyError):
        return f"loudnorm={target}"


def compose_master(base: Path, overlays: list[dict[str, Any]], spec: dict[str, Any], out: Path,
                   crf: int = 14, look: dict[str, Any] | None = None, fontsdir: Path | None = None) -> dict[str, Any]:
    """overlays: [{"file": Path, "start": s}] en orden de apilado (el último queda encima). Un `.ass` se quema con
    libass en su sitio de la pila (texto vectorial a la resolución de entrega); `fontsdir`: fuentes del kit.

    Entrega: resolución del perfil, fps de la fuente sin pasarse (`delivery_fps`), HDR -> SDR Rec.709, H.264
    High 8 bit; con `bitrate_mbps` en el perfil, ABR al objetivo con techo `max_bitrate_mbps` (un CRF puro
    deja el grafismo plano por debajo del mínimo de la red); sin él, CRF con techo. GOP de 2 s."""
    from studio.platforms import delivery_fps, target_bitrate_mbps

    w, h = spec["resolution"]
    info = probe(base)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    base_fps = _fps(v)
    fps = delivery_fps(base_fps, spec)
    inputs = ["-i", str(base)]
    from studio.gfx.ass import ffmpeg_filter, shift

    ass_files: dict[int, Path] = {}      # overlays ASS: se queman con libass, no son una entrada de vídeo
    n_in = 0
    in_idx: dict[int, int] = {}
    for i, o in enumerate(overlays):
        f = Path(o["file"])
        if f.suffix.lower() == ".ass":
            start = float(o.get("start", 0))
            if start:                    # libass no tiene desfase: se desplazan los tiempos en una copia
                moved = out.parent / f".{f.stem}.shift{i}.ass"
                moved.parent.mkdir(parents=True, exist_ok=True)
                moved.write_text(shift(f.read_text(encoding="utf-8-sig"), start), encoding="utf-8")
                f = moved
            ass_files[i] = f
            continue
        dec = ["-c:v", "libvpx-vp9"] if f.suffix == ".webm" else []     # decodificador VP9 con alfa
        inputs += ["-itsoffset", f"{float(o.get('start', 0)):.3f}", *dec, "-i", str(f)]
        n_in += 1
        in_idx[i] = n_in
    sdr = sdr_filter(v)
    color = look_filter(look)
    chain = [f"[0:v]{sdr + ',' if sdr else ''}scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
             f"crop={w}:{h},{color + ',' if color else ''}fps={fps},format=yuv444p[v0]"]
    for i in range(len(overlays)):
        if i in ass_files:               # a la resolución de entrega: libass escala su PlayRes al vídeo
            chain.append(f"[v{i}]{ffmpeg_filter(ass_files[i], fontsdir)}[v{i + 1}]")
            continue
        chain.append(f"[{in_idx[i]}:v]fps={fps},scale={w}:{h}:flags=lanczos,format=rgba[o{i}]")
        chain.append(f"[v{i}][o{i}]overlay=0:0:eof_action=pass:format=auto[v{i + 1}]")
    archive = spec.get("codec") == "prores"
    pix = "yuv422p10le" if archive else "yuv420p"
    chain.append(f"[v{len(overlays)}]format={pix}[vout]")
    tags = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    if archive:   # master de archivo: ProRes 10 bit 4:2:2, sin techo de bitrate
        venc = ["-c:v", "prores_ks", "-profile:v", str(spec.get("prores_profile", 3)), "-vendor", "apl0",
                "-pix_fmt", pix, *tags]
    else:
        maxrate = float(spec.get("max_bitrate_mbps", 20))
        target = target_bitrate_mbps(spec, fps)
        rate = (["-b:v", f"{target:g}M"] if target else ["-crf", str(crf)])
        gop = max(1, round(fps * 2))
        venc = ["-c:v", "libx264", "-profile:v", spec.get("profile", "high"), "-preset", "slow", "-tune", "film",
                *rate, "-maxrate", f"{maxrate:g}M", "-bufsize", f"{maxrate * 2:g}M", "-g", str(gop),
                "-keyint_min", str(max(1, round(fps))), "-pix_fmt", pix, *tags]
    amap, aenc = [], ["-an"]
    if has_audio:
        lufs, tp = spec.get("loudness_lufs", -14), spec.get("true_peak_dbtp", -1)
        # margen 0.5 dB: el AAC añade picos inter-muestra (medido: TP=-1 -> -0.8 dBTP)
        chain.append(f"[0:a]{loudnorm_filter(base, lufs, tp - 0.5)},aresample=48000[aout]")
        aenc = (["-c:a", spec["audio_codec"], "-ar", "48000"] if spec.get("audio_codec") else
                ["-c:a", "aac", "-b:a", f"{int(spec.get('audio_kbps', 256))}k", "-ar", "48000"])
        amap = ["-map", "[aout]"]
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chain),
                    "-map", "[vout]", *amap, *venc, *aenc, "-t", info["format"]["duration"],
                    *([] if archive else ["-movflags", "+faststart"]), str(out)], check=True)
    m = measure(out, base_duration=float(info["format"]["duration"]))
    m["source_fps"] = round(base_fps, 3)
    m["source_hdr"] = is_hdr(v)
    return m


def black_segments(path: Path, min_s: float = 0.2) -> list[tuple[float, float]]:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf", f"blackdetect=d={min_s}:pix_th=0.05",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stderr
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]


def measure(path: Path, base_duration: float | None = None, *, blacks: bool = False,
            base: Path | None = None) -> dict[str, Any]:
    """Medidas de un master (ffprobe + ebur128). blacks: tramos en negro; con `base`, los negros que la base
    ya tenía (un fundido del propio material) no cuentan."""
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
    if blacks:
        found = black_segments(path)
        if base is not None:
            inherited = black_segments(base)
            found = [b for b in found if not any(a0 - 0.3 <= b[0] and b[1] <= a1 + 0.3 for a0, a1 in inherited)]
        m["black_segments"] = [[round(a, 2), round(b, 2)] for a, b in found]
    return m
