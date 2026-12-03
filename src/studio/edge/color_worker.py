"""Medición de color (capacidad `media.color`, cola studio-media).

El colorista sin NLE decide un look (`look_v{n}.json`) que solo se aplica en el master. Esta capacidad
le da ojos deterministas (regla 3): saca fotogramas de los planos pedidos, les aplica el look con el
MISMO filtro que el master (`look_filter`) y mide antes/después:

- luma (percentiles 0.5/99.5 y media), % de altas quemadas y de negros aplastados
- saturación media global y de la zona magenta (máscara tomada del "antes", la misma en ambos)
- tono de la piel (máscara YCbCr) en grados de matiz y su desplazamiento, y su ángulo en el vectorscopio
  con la distancia a la línea de piel (123°)
- entre planos consecutivos (en el orden pedido): diferencia de exposición en stops y ΔE (CIE76)

Sube los stills antes/después a silver para la aprobación.
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from temporalio import activity

try:  # extra `gfx` (la imagen lo trae; un entorno sin él puede importar el módulo y registrar la activity)
    import numpy as np
    from PIL import Image
except ImportError:  # pragma: no cover
    np = Image = None  # type: ignore[assignment]

from studio.edge.inputs import fetch_input
from studio.medallion.store import MediaStore
from studio.models import CapabilityJob, CapabilityResult

MAX_SHOTS = 12
_ANALYSIS_W = 540


def _frame(video: Path, t: float, out: Path, vf: str = "") -> Path:
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", str(video), "-frames:v", "1"]
    if vf:
        cmd += ["-vf", vf]
    subprocess.run([*cmd, str(out)], check=True)
    if not out.exists():
        raise ValueError(f"No hay fotograma en {t} s de {video.name} (¿pasa del final?)")
    return out


def _rgb(path: Path) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if im.width > _ANALYSIS_W:
        im = im.resize((_ANALYSIS_W, round(im.height * _ANALYSIS_W / im.width)))
    return np.asarray(im, dtype=np.float32) / 255.0


def _hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn
    s = np.where(mx > 0, d / np.maximum(mx, 1e-6), 0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    dd = np.maximum(d, 1e-6)
    h = np.select([mx == r, mx == g], [((g - b) / dd) % 6, (b - r) / dd + 2], (r - g) / dd + 4) * 60
    return np.where(d > 0, h, 0), s, mx


def _lin(rgb: np.ndarray) -> np.ndarray:
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def _lab_mean(rgb: np.ndarray) -> list[float]:
    lin = _lin(rgb).reshape(-1, 3)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    lab = np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], -1)
    return [round(float(v), 2) for v in lab.mean(0)]


SKIN_LINE_DEG = 123.0   # línea de piel (I-line) del vectorscopio: ángulo de (Cb, Cr) desde +Cb


def _vectorscope_deg(rgb: np.ndarray) -> float | None:
    """Ángulo medio (circular) en el vectorscopio YCbCr de unos píxeles RGB [0,1] (N, 3)."""
    if rgb.size == 0:
        return None
    r, g, b = rgb[:, 0] * 255, rgb[:, 1] * 255, rgb[:, 2] * 255
    cb = -0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 0.5 * r - 0.418688 * g - 0.081312 * b
    a = np.arctan2(cr, cb)
    return round(math.degrees(math.atan2(float(np.sin(a).mean()), float(np.cos(a).mean()))) % 360, 1)


def masks(rgb: np.ndarray) -> dict[str, np.ndarray]:
    """Máscaras sobre el fotograma ORIGINAL: magenta (pared/fondo) y piel (YCbCr clásico)."""
    h, s, v = _hsv(rgb)
    r, g, b = rgb[..., 0] * 255, rgb[..., 1] * 255, rgb[..., 2] * 255
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return {"magenta": (h >= 270) & (h <= 345) & (s > 0.25) & (v > 0.2),
            "skin": (cb >= 77) & (cb <= 127) & (cr >= 133) & (cr <= 173) & (v > 0.2) & (s > 0.1)}


def _hue_mean(h: np.ndarray) -> float | None:
    if h.size == 0:
        return None
    a = np.deg2rad(h)
    return round(math.degrees(math.atan2(float(np.sin(a).mean()), float(np.cos(a).mean()))) % 360, 1)


def measure(rgb: np.ndarray, m: dict[str, np.ndarray]) -> dict[str, Any]:
    h, s, _ = _hsv(rgb)
    y = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]) * 100
    mag, skin = m["magenta"], m["skin"]
    return {
        "luma_p0_5": round(float(np.percentile(y, 0.5)), 1), "luma_p99_5": round(float(np.percentile(y, 99.5)), 1),
        "luma_mean": round(float(y.mean()), 1),
        "clip_high_pct": round(float((y >= 98).mean() * 100), 2),
        "crush_low_pct": round(float((y <= 2).mean() * 100), 2),
        "sat_mean": round(float(s.mean()), 4),
        "magenta_area_pct": round(float(mag.mean() * 100), 1),
        "magenta_sat_mean": round(float(s[mag].mean()), 4) if mag.any() else None,
        "skin_area_pct": round(float(skin.mean() * 100), 1),
        "skin_hue_deg": _hue_mean(h[skin]) if skin.any() else None,
        "skin_vectorscope_deg": _vectorscope_deg(rgb[skin]) if skin.any() else None,
        "lab_mean": _lab_mean(rgb),
        "lin_luminance": float((_lin(rgb) @ np.array([0.2126, 0.7152, 0.0722])).mean()),
    }


REVIEW_W, REVIEW_H = 1080, 1920   # stills para revisar: 1080x1920 JPG (el 4K PNG de 7 MB no se revisa)


def _review_jpg(src: Path, out: Path) -> Path:
    im = Image.open(src).convert("RGB")
    im.thumbnail((REVIEW_W, REVIEW_H), Image.LANCZOS)
    im.save(out, "JPEG", quality=90)
    return out


def _font(size: int) -> Any:
    from PIL import ImageFont
    for name in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _pair(before: Path, after: Path, entry: dict[str, Any], out: Path) -> Path:
    """ANTES | DESPUÉS lado a lado (540x960 cada uno, proporción intacta) con las cifras clave debajo."""
    from PIL import ImageDraw
    tw, th = REVIEW_W // 2, REVIEW_H // 2
    tiles = []
    for f in (before, after):
        im = Image.open(f).convert("RGB")
        im.thumbnail((tw, th), Image.LANCZOS)
        tile = Image.new("RGB", (tw, th), (0, 0, 0))
        tile.paste(im, ((tw - im.width) // 2, (th - im.height) // 2))
        tiles.append(tile)
    band = 120
    sheet = Image.new("RGB", (tw * 2, th + band), (12, 16, 24))
    for k, tile in enumerate(tiles):
        sheet.paste(tile, (k * tw, 0))
    d = ImageDraw.Draw(sheet)
    for k, label in enumerate(("ANTES", "DESPUÉS")):
        d.rectangle((k * tw, 0, k * tw + 170, 44), fill=(0, 0, 0))
        d.text((k * tw + 12, 6), label, fill=(255, 212, 59), font=_font(30))
    b, a = entry["before"], entry.get("after") or entry["before"]
    mag = _pct_change(b["magenta_sat_mean"], a["magenta_sat_mean"])
    sat = _pct_change(b["sat_mean"], a["sat_mean"]) or 0.0
    lines = [entry["shot"],
             f"magenta sat {'' if mag is None else f'{mag:+.0f}%'}   saturación {sat:+.0f}%"
             f"   piel→línea {_hue_shift(SKIN_LINE_DEG, b.get('skin_vectorscope_deg'))}° → "
             f"{_hue_shift(SKIN_LINE_DEG, a.get('skin_vectorscope_deg'))}°",
             f"luma {a['luma_p0_5']}–{a['luma_p99_5']}   altas quemadas {a['clip_high_pct']}%   "
             f"negros aplastados {a['crush_low_pct']}%"]
    for j, ln in enumerate(lines):
        d.text((14, th + 8 + j * 36), ln, fill=(245, 247, 250), font=_font(24 if j else 20))
    sheet.save(out, "JPEG", quality=90)
    return out


def _pct_change(a: float | None, b: float | None) -> float | None:
    return None if not a or b is None else round((b - a) / a * 100, 1)


def _hue_shift(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(abs((b - a + 180) % 360 - 180), 1)


def compare(shots: list[dict[str, Any]]) -> dict[str, Any]:
    """Resumen: cambio del look por plano y continuidad entre planos consecutivos (sobre el "después")."""
    per, cont = [], []
    for sh in shots:
        b, a = sh["before"], sh.get("after") or sh["before"]
        per.append({"shot": sh["shot"],
                    "sat_change_pct": _pct_change(b["sat_mean"], a["sat_mean"]),
                    "magenta_sat_change_pct": _pct_change(b["magenta_sat_mean"], a["magenta_sat_mean"]),
                    "skin_hue_shift_deg": _hue_shift(b["skin_hue_deg"], a["skin_hue_deg"]),
                    "skin_line_offset_deg": _hue_shift(SKIN_LINE_DEG, a.get("skin_vectorscope_deg")),
                    "clip_high_pct": a["clip_high_pct"], "crush_low_pct": a["crush_low_pct"],
                    "luma_range": [a["luma_p0_5"], a["luma_p99_5"]]})
    for prev, cur in zip(shots, shots[1:], strict=False):
        p, c = prev.get("after") or prev["before"], cur.get("after") or cur["before"]
        de = math.dist(p["lab_mean"], c["lab_mean"])
        stops = math.log2(max(c["lin_luminance"], 1e-6) / max(p["lin_luminance"], 1e-6))
        cont.append({"from": prev["shot"], "to": cur["shot"], "delta_e": round(de, 2),
                     "exposure_stops": round(stops, 3)})
    return {"per_shot": per, "continuity": cont}


@activity.defn
def color_check_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    """params: shots [{asset_path, t_s}] (orden = orden del montaje, máx. 12), out_dir (silver/...) y
    look_path (look_v{n}.json en silver) o look inline {"lut", "eq"}. Sin look solo mide el original."""
    from studio.gfx.composite import look_filter

    p = job.params
    shots = p.get("shots") or []
    if not 0 < len(shots) <= MAX_SHOTS:
        raise ValueError(f"shots: entre 1 y {MAX_SHOTS} [{{asset_path, t_s}}]")
    out_dir = str(p["out_dir"]).rstrip("/")
    if not out_dir.startswith("silver/"):
        raise ValueError("out_dir debe estar en silver/")
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        look = dict(p.get("look") or {})
        if p.get("look_path"):
            f = fetch_input(store, p["look_path"], job.branch, work / "in" / "look.json")
            look = {**json.loads(f.read_text("utf-8")), **look}
        if look.get("lut"):
            look["lut"] = str(fetch_input(store, look["lut"], job.branch, work / "in" / look["lut"]))
        vf = look_filter(look or None)
        cache: dict[str, Path] = {}
        results, refs = [], []
        for i, sh in enumerate(shots):
            path, t = str(sh["asset_path"]), float(sh["t_s"])
            if path not in cache:
                cache[path] = fetch_input(store, path, job.branch, work / "src" / path)
            activity.heartbeat(f"{path}@{t}")
            name = f"{i:02d}_{Path(path).parent.name or Path(path).stem}_{t:07.2f}s".replace(".", "_")
            before = _frame(cache[path], t, work / f"before_{name}.png")      # medida a resolución completa
            rgb_b = _rgb(before)
            m = masks(rgb_b)
            entry: dict[str, Any] = {"shot": f"{path}@{t}s", "before": measure(rgb_b, m)}
            meta = {"source": path, "t_s": str(t)}
            refs.append(store.put_file(_review_jpg(before, work / f"before_{name}.jpg"),
                                       f"{out_dir}/before_{name}.jpg", job.branch, "image", meta))
            if vf:
                after = _frame(cache[path], t, work / f"after_{name}.png", vf)
                entry["after"] = measure(_rgb(after), m)
                meta = {**meta, "look": p.get("look_path", "inline")}
                refs.append(store.put_file(_review_jpg(after, work / f"after_{name}.jpg"),
                                           f"{out_dir}/after_{name}.jpg", job.branch, "image", meta))
                pair = _pair(before, after, entry, work / f"pair_{name}.jpg")
                refs.append(store.put_file(pair, f"{out_dir}/pair_{name}.jpg", job.branch, "image", meta))
                entry["review"] = f"{out_dir}/pair_{name}.jpg"
            results.append(entry)
        store.commit(job.branch, f"[{job.requested_by}] medición de color {out_dir}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "ffmpeg",
                            ok=True, outputs=refs,
                            detail={"look": look_filter(look or None) or "(sin look)", "shots": results,
                                    "summary": compare(results)})
