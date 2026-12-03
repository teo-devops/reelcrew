"""Medidas de estilo de un vídeo (ADR-0012): lo que se puede medir lo mide el código, no un LLM a ojo.

Ritmo (planos), habla (frases), subtítulos y rótulos (OCR), movimiento (zoom y punch-in), transiciones en los
cortes, color (paleta, luma, saturación) y audio (música bajo la voz, SFX en cortes). La MISMA función mide una
referencia y nuestro master: el QA compara números iguales.

Cada sección es independiente y tolerante: si una falla (vídeo sin audio, sin texto…) se anota y el resto sigue.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

HOOK_S = 3.0


# ---------------------------------------------------------------- decodificación
def probe_video(video: Path) -> dict[str, Any]:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    n, _, d = str(v.get("r_frame_rate", "30/1")).partition("/")
    return {"width": int(v["width"]), "height": int(v["height"]), "fps": float(n) / float(d or 1),
            "duration": float(info["format"].get("duration", 0)),
            "has_audio": any(s["codec_type"] == "audio" for s in info["streams"])}


def iter_frames(video: Path, width: int, fps: float | None = None, start: float = 0.0,
                dur: float | None = None) -> Iterator[tuple[float, np.ndarray]]:
    """(t, RGB) a `width` px de ancho; a `fps` o a los fps del vídeo. Por flujo: no carga el vídeo en memoria."""
    info = probe_video(video)
    h = int(round(info["height"] * width / info["width"] / 2) * 2)
    rate = fps or info["fps"]
    cmd = ["ffmpeg", "-v", "error", *(["-ss", f"{start:.3f}"] if start else []), "-i", str(video),
           *(["-t", f"{dur:.3f}"] if dur else []), "-vf", f"fps={rate},scale={width}:{h}",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = width * h * 3
    i = 0
    try:
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield start + i / rate, np.frombuffer(buf, np.uint8).reshape(h, width, 3)
            i += 1
    finally:
        proc.kill()
        proc.wait()


def frame_at(video: Path, t: float, width: int) -> np.ndarray | None:
    return next((f for _, f in iter_frames(video, width, start=max(0.0, t), dur=0.2)), None)


def audio_rms_db(video: Path, hop_s: float = 0.05) -> np.ndarray:
    """Energía en dBFS por ventana de `hop_s` (mono 16 kHz)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    hop = int(16000 * hop_s)
    n = len(x) // hop
    if n == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def _luma(rgb: np.ndarray) -> float:
    return float((0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).mean() / 255)


def _sharpness(rgb: np.ndarray) -> float:
    g = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


# ---------------------------------------------------------------- ritmo
def rhythm(cuts: list[float], duration: float) -> dict[str, Any]:
    """Planos desde los tiempos de corte (s). ASL = duración media de plano."""
    edges = [0.0, *sorted(c for c in cuts if 0 < c < duration), duration]
    shots = [round(b - a, 3) for a, b in zip(edges, edges[1:], strict=False) if b - a > 0.04]
    curve = [sum(1 for c in cuts if w <= c < w + 5) for w in range(0, int(duration) + 1, 5)]
    return {"shots": len(shots), "asl_s": round(statistics.mean(shots), 2) if shots else duration,
            "median_shot_s": round(statistics.median(shots), 2) if shots else duration,
            "longest_shot_s": max(shots, default=duration), "cuts_per_min": round(len(cuts) / duration * 60, 1)
            if duration else 0, "hook_cuts": sum(1 for c in cuts if c < HOOK_S), "cuts_per_5s": curve}


# ---------------------------------------------------------------- habla
def speech(sents: dict[str, Any], duration: float) -> dict[str, Any]:
    words = [w for s in sents.get("sentences", []) for w in s["words"]]
    if not words:
        return {"words": 0, "wpm": 0.0}
    talk = sum(w["e"] - w["s"] for w in words)
    pauses = [s["pause_before"] for s in sents["sentences"][1:]]
    return {"words": len(words), "wpm": round(len(words) / duration * 60, 1) if duration else 0,
            "speech_ratio": round(talk / duration, 2) if duration else 0,
            "filler_ratio": round(sum(bool(w.get("filler")) for w in words) / len(words), 3),
            "mean_pause_s": round(statistics.mean(pauses), 2) if pauses else 0.0,
            "first_word_s": round(words[0]["s"], 2),
            "hook_text": " ".join(w["w"] for w in words if w["s"] < HOOK_S)}


# ---------------------------------------------------------------- transiciones
def classify_transition(lumas: list[float], diffs: list[float], sharp: list[float]) -> str:
    """Una ventana de fotogramas alrededor de un corte -> cut | flash | fade | whip | dissolve."""
    if not lumas:
        return "cut"
    mid = len(lumas) // 2
    side = statistics.mean([lumas[0], lumas[-1]])
    if max(lumas) > 0.85 and max(lumas) - side > 0.25:
        return "flash"
    if min(lumas) < 0.08 and side > 0.18:
        return "fade"
    if sharp and min(sharp) < 0.35 * statistics.median(sharp):
        return "whip"
    if diffs:
        peak = max(diffs)
        big = [d for d in diffs if d > 0.35 * peak]
        if peak > 0 and len(big) >= 3 and max(diffs) < 3 * statistics.median(big):
            return "dissolve"
    del mid
    return "cut"


def transitions(video: Path, cuts: list[float], width: int = 160) -> dict[str, Any]:
    kinds: dict[str, int] = {}
    per_cut = []
    for c in cuts:
        frames = [f for _, f in iter_frames(video, width, start=max(0.0, c - 0.25), dur=0.5)]
        if len(frames) < 3:
            continue
        lum = [_luma(f) for f in frames]
        diff = [float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean() / 255)
                for a, b in zip(frames, frames[1:], strict=False)]
        sh = [_sharpness(f) for f in frames]
        k = classify_transition(lum, diff, sh)
        kinds[k] = kinds.get(k, 0) + 1
        per_cut.append({"t": round(c, 2), "type": k})
    total = sum(kinds.values()) or 1
    return {"counts": kinds, "share": {k: round(v / total, 2) for k, v in kinds.items()}, "per_cut": per_cut}


# ---------------------------------------------------------------- movimiento (zoom / punch-in)
def scale_between(a: np.ndarray, b: np.ndarray) -> float | None:
    """Escala de b respecto a a (1.1 = 10 % más cerca) con ORB + afín parcial; None si no se puede estimar."""
    import cv2

    ga, gb = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
    orb = cv2.ORB_create(800)
    ka, da = orb.detectAndCompute(ga, None)
    kb, db = orb.detectAndCompute(gb, None)
    if da is None or db is None or len(ka) < 12 or len(kb) < 12:
        return None
    matches = sorted(cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db), key=lambda m: m.distance)[:200]
    if len(matches) < 12:
        return None
    pa = np.float32([ka[m.queryIdx].pt for m in matches])
    pb = np.float32([kb[m.trainIdx].pt for m in matches])
    m, inl = cv2.estimateAffinePartial2D(pa, pb, method=cv2.RANSAC, ransacReprojThreshold=3.0)
    if m is None or inl is None or inl.sum() < 10:
        return None
    return float(np.hypot(m[0, 0], m[1, 0]))


def motion(video: Path, cuts: list[float], duration: float, width: int = 360, fps: float = 4.0) -> dict[str, Any]:
    """Punch-ins (salto de escala ≥ 6 % entre dos muestras seguidas, sin cambio de plano) y zooms lentos (deriva
    de escala ≥ 5 % dentro de un plano). Un "corte" que en realidad es un punch-in se cuenta aquí."""
    samples = list(iter_frames(video, width, fps=fps))
    edges = [0.0, *sorted(cuts), duration + 1]
    punch, slow = [], 0
    for a, b in zip(edges, edges[1:], strict=False):
        shot = [(t, f) for t, f in samples if a <= t < b]
        drift = 1.0
        for (_, f0), (t1, f1) in zip(shot, shot[1:], strict=False):
            s = scale_between(f0, f1)
            if s is None:
                continue
            if abs(s - 1) >= 0.06:
                punch.append({"t": round(t1, 2), "scale": round(s, 3)})
            else:
                drift *= s
        if abs(drift - 1) >= 0.05:
            slow += 1
    jump_cuts = []                         # cortes que son un salto de zoom sobre la misma toma
    for c in cuts:
        before = next((f for t, f in reversed(samples) if t < c - 0.05), None)
        after = next((f for t, f in samples if t > c + 0.05), None)
        if before is not None and after is not None:
            s = scale_between(before, after)
            if s is not None and abs(s - 1) >= 0.06:
                jump_cuts.append({"t": round(c, 2), "scale": round(s, 3)})
    every = punch + jump_cuts
    return {"punch_ins": len(every), "punch_ins_per_min": round(len(every) / duration * 60, 1) if duration else 0,
            "mean_punch_scale": round(statistics.mean(p["scale"] for p in every), 3) if every else 1.0,
            "slow_zoom_shots": slow, "events": sorted(every, key=lambda p: p["t"])[:40]}


# ---------------------------------------------------------------- color
def palette(frames: list[np.ndarray], k: int = 6, seed: int = 0) -> list[dict[str, Any]]:
    """Paleta dominante (k-means sencillo sobre píxeles muestreados): [{hex, share}] de mayor a menor."""
    if not frames:
        return []
    px = np.concatenate([f[::8, ::8].reshape(-1, 3) for f in frames]).astype(np.float32)
    rng = np.random.default_rng(seed)
    cent = px[rng.choice(len(px), size=min(k, len(px)), replace=False)]
    for _ in range(12):
        lab = np.argmin(((px[:, None, :] - cent[None]) ** 2).sum(-1), axis=1)
        cent = np.array([px[lab == i].mean(0) if (lab == i).any() else cent[i] for i in range(len(cent))])
    share = np.bincount(lab, minlength=len(cent)) / len(px)
    order = np.argsort(-share)
    return [{"hex": "#{:02X}{:02X}{:02X}".format(*(int(v) for v in cent[i])), "share": round(float(share[i]), 3)}
            for i in order]


def color(video: Path, cuts: list[float], duration: float, width: int = 320) -> dict[str, Any]:
    edges = [0.0, *sorted(cuts), duration]
    mids = [(a + b) / 2 for a, b in zip(edges, edges[1:], strict=False)][:40]
    frames = [f for t in mids if (f := frame_at(video, t, width)) is not None]
    if not frames:
        return {}
    hsv_s = []
    for f in frames:
        mx, mn = f.max(-1).astype(np.float32), f.min(-1).astype(np.float32)
        hsv_s.append(float(np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0).mean()))
    lum = [_luma(f) for f in frames]
    return {"palette": palette(frames), "luma_mean": round(statistics.mean(lum), 3),
            "luma_spread": round(statistics.pstdev(lum), 3), "saturation_mean": round(statistics.mean(hsv_s), 3)}


# ---------------------------------------------------------------- audio
def audio(video: Path, sents: dict[str, Any], cuts: list[float]) -> dict[str, Any]:
    db = audio_rms_db(video)
    if not len(db):
        return {"has_audio": False}
    hop = 0.05
    speech_mask = np.zeros(len(db), bool)
    for s in sents.get("sentences", []):
        for w in s["words"]:
            speech_mask[int(w["s"] / hop): int(w["e"] / hop) + 1] = True
    voice = db[speech_mask] if speech_mask.any() else db
    gaps = db[~speech_mask]
    voice_db = float(np.median(voice)) if len(voice) else -90.0
    bed_db = float(np.median(gaps)) if len(gaps) else -90.0
    music = len(gaps) > 10 and bed_db > -45
    sfx = 0
    for c in cuts:
        i = int(c / hop)
        win = db[max(0, i - 3): i + 4]
        ctx = db[max(0, i - 20): i + 21]
        if len(win) and len(ctx) and win.max() - np.median(ctx) > 6:
            sfx += 1
    return {"has_audio": True, "music_bed": bool(music), "bed_db": round(bed_db, 1),
            "bed_under_voice_db": round(bed_db - voice_db, 1) if music else None,
            "sfx_on_cuts_ratio": round(sfx / len(cuts), 2) if cuts else 0.0}


# ---------------------------------------------------------------- texto en pantalla (OCR)
_OCR: Any = None


def _ocr() -> Any:
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR = RapidOCR()
    return _OCR


def _norm(t: str) -> str:
    return re.sub(r"[^\wáéíóúüñ ]", "", t.lower()).strip()


def _geom(box: list[list[float]]) -> tuple[float, float, float, float]:
    xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _rect(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def join_lines(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une los trozos que el OCR separa de una misma línea («ESTO NO LO» + «SABIAS»): misma altura y huecos
    horizontales de menos de 1,5 alturas de letra."""
    rows: list[list[dict[str, Any]]] = []
    for it in sorted(items, key=lambda i: (_geom(i["box"])[1] + _geom(i["box"])[3]) / 2):
        x0, y0, x1, y1 = _geom(it["box"])
        h, yc = y1 - y0, (y0 + y1) / 2
        for row in rows:
            rx0, ry0, rx1, ry1 = _geom(row[-1]["box"])
            if abs((ry0 + ry1) / 2 - yc) < 0.5 * max(h, ry1 - ry0) and any(
                    max(x0 - _geom(o["box"])[2], _geom(o["box"])[0] - x1) < 1.5 * max(h, ry1 - ry0) for o in row):
                row.append(it)
                break
        else:
            rows.append([it])
    out = []
    for row in rows:
        row.sort(key=lambda i: _geom(i["box"])[0])
        g = [_geom(i["box"]) for i in row]
        box = _rect(min(a[0] for a in g), min(a[1] for a in g), max(a[2] for a in g), max(a[3] for a in g))
        out.append({**row[0], "text": " ".join(i["text"].strip() for i in row),
                    "score": min(i["score"] for i in row), "box": box})
    return out


def _same_place(a: list[list[float]], b: list[list[float]], loose: bool = False) -> bool:
    """Mismo sitio: cajas que se solapan (IoU ≥ 0,3). `loose` (cifras): la caja crece o encoge con el número de
    dígitos, así que basta con la misma línea (solape vertical ≥ 50 %) y algún solape horizontal."""
    ax0, ay0, ax1, ay1 = _geom(a)
    bx0, by0, bx1, by1 = _geom(b)
    iw, ih = max(0.0, min(ax1, bx1) - max(ax0, bx0)), max(0.0, min(ay1, by1) - max(ay0, by0))
    if loose:
        return iw > 0 and ih >= 0.5 * min(ay1 - ay0, by1 - by0)
    inter = iw * ih
    union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
    return union > 0 and inter / union >= 0.3


DIGITS = re.compile(r"^[\d\s:.,%/+-]+$")


def _similar(a: str, b: str) -> bool:
    """Misma lectura con ruido de OCR: muy parecidas o una contiene a la otra (texto que se va revelando)."""
    from difflib import SequenceMatcher

    return a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.6


def text_events(samples: list[tuple[float, list[dict[str, Any]]]], step: float) -> list[dict[str, Any]]:
    """Agrupa lecturas OCR por fotograma en eventos (un rótulo o un golpe de subtítulo).

    Se sigue cada texto por su posición: en el mismo sitio y con texto parecido es el mismo evento (el OCR lee
    distinto de un fotograma a otro); en el mismo sitio y solo cifras que cambian es un contador (un evento,
    `dynamic`); en el mismo sitio con otro texto es un golpe nuevo (así se cuentan los subtítulos)."""
    events: list[dict[str, Any]] = []
    for t, raw in samples:
        live = [e for e in events if t - e["end"] <= step * 1.5]
        taken: set[int] = set()
        for it in join_lines(raw):
            key = _norm(it["text"])
            if not key:
                continue
            match = None
            for e in live:
                counter = bool(DIGITS.match(key)) and bool(DIGITS.match(e["key"]))
                if id(e) in taken or not _same_place(e["boxes"][-1]["box"], it["box"], loose=counter):
                    continue
                if counter or any(_similar(key, k) for k in e["readings"]):
                    match = e
                    e["dynamic"] = e["dynamic"] or (counter and key not in e["readings"])
                    break
            if match is None:
                match = {"start": t, "end": t + step, "boxes": [], "readings": {}, "texts": {}, "dynamic": False}
                events.append(match)
            taken.add(id(match))
            match["end"] = t + step
            match["boxes"].append(it)
            match["readings"][key] = match["readings"].get(key, 0) + 1
            match["texts"].setdefault(key, it["text"].strip())
            # la lectura más repetida es el texto del evento
            match["key"] = max(match["readings"], key=lambda k: (match["readings"][k], len(k)))
            match["text"] = match["texts"][match["key"]]
            if match["dynamic"]:                              # un contador: se enseña su recorrido
                first, last = next(iter(match["texts"].values())), it["text"].strip()
                match["text"] = f"{first} … {last}"
    # una cifra suelta en un solo fotograma es ruido del OCR (texturas que parecen números), no un rótulo
    keep = [e for e in events if not (len(e["boxes"]) == 1 and DIGITS.match(e["key"]))]
    return sorted(keep, key=lambda e: (e["start"], _geom(e["boxes"][0]["box"])[1]))   # por tiempo y de arriba abajo


def is_subtitle(ev: dict[str, Any], words: list[dict[str, Any]]) -> bool:
    """¿El texto repite lo que se dice en ese momento? (≥ 60 % de sus palabras dichas en ±1 s)."""
    near = {_norm(w["w"]) for w in words if ev["start"] - 1.0 <= w["s"] <= ev["end"] + 1.0}
    toks = [t for t in ev["key"].split() if t]
    return bool(toks) and sum(t in near for t in toks) / len(toks) >= 0.6


def _text_color(frame: np.ndarray, box: list[list[float]]) -> str:
    xs, ys = [int(p[0]) for p in box], [int(p[1]) for p in box]
    crop = frame[max(0, min(ys)):max(ys), max(0, min(xs)):max(xs)].reshape(-1, 3).astype(np.float32)
    if len(crop) < 20:
        return ""
    lum = crop @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    hi = crop[lum >= np.percentile(lum, 85)]             # el trazo del texto suele ser lo más claro o lo más
    lo = crop[lum <= np.percentile(lum, 15)]             # oscuro de su caja: se toma el extremo menos frecuente
    pick = hi if np.std(lum) == 0 or hi.mean() > 128 else lo
    c = pick.mean(0)
    return "#{:02X}{:02X}{:02X}".format(*(int(v) for v in c))


def on_screen_text(video: Path, words: list[dict[str, Any]], width: int = 720, fps: float = 3.0) -> dict[str, Any]:
    ocr = _ocr()
    samples, frames = [], {}
    for t, f in iter_frames(video, width, fps=fps):
        res, _ = ocr(f)
        items = [{"text": r[1], "score": float(r[2]), "box": r[0], "h": f.shape[0], "w": f.shape[1]}
                 for r in (res or []) if float(r[2]) >= 0.6 and len(r[1].strip()) >= 2]
        samples.append((t, items))
        if items:
            frames[round(t, 3)] = f
    evs = text_events(samples, 1 / fps)
    subs = [e for e in evs if is_subtitle(e, words)]
    titles = [e for e in evs if e not in subs]

    def stats(es: list[dict[str, Any]]) -> dict[str, Any]:
        if not es:
            return {"count": 0}
        ys = [statistics.mean(p[1] for p in b["box"]) / b["h"] for e in es for b in e["boxes"]]
        hs = [(max(p[1] for p in b["box"]) - min(p[1] for p in b["box"])) / b["h"] for e in es for b in e["boxes"]]
        texts = [e["text"] for e in es]
        upper = sum(t.upper() == t for t in texts) / len(texts)
        starts = [e["start"] for e in es]
        sync = sum(any(abs(w["s"] - s) <= 0.35 for w in words) for s in starts) / len(starts)
        cols = [c for e in es[:20] if (fr := frames.get(round(e["start"], 3))) is not None
                and (c := _text_color(fr, e["boxes"][0]["box"]))]
        return {"count": len(es), "dynamic": sum(bool(e.get("dynamic")) for e in es),
                "band_y": round(statistics.median(ys), 3),
                "band_y_range": [round(min(ys), 3), round(max(ys), 3)], "text_height": round(statistics.median(hs), 4),
                "uppercase": round(upper, 2),
                "words_per_hit": round(statistics.median(len(t.split()) for t in texts), 1),
                "hit_s": round(statistics.median(e["end"] - e["start"] for e in es), 2),
                "word_sync": round(sync, 2), "colors": sorted(set(cols))[:6], "examples": texts[:12]}

    return {"subtitles": stats(subs), "titles": stats(titles),
            "title_events": [{"t": round(e["start"], 2), "text": e["text"], "dynamic": bool(e.get("dynamic")),
                              "y": round(statistics.mean(p[1] for p in e["boxes"][0]["box"]) / e["boxes"][0]["h"], 3)}
                             for e in titles[:30]]}


# ---------------------------------------------------------------- todo junto
def measure_video(video: Path, sents: dict[str, Any] | None, scenes: dict[str, Any] | None) -> dict[str, Any]:
    """Todas las medidas de estilo de un vídeo. `sents`/`scenes`: de la transcripción (vacíos si no hay voz)."""
    from studio.gfx.composite import measure as tech_measure

    info = probe_video(video)
    dur = info["duration"]
    cuts = [round(s["start"], 3) for s in (scenes or {}).get("scenes", [])[1:]]
    words = [w for s in (sents or {}).get("sentences", []) for w in s["words"]]
    out: dict[str, Any] = {"format": {**info}, "errors": {}}
    sections = {
        "technical": lambda: tech_measure(video),
        "rhythm": lambda: rhythm(cuts, dur),
        "speech": lambda: speech(sents or {}, dur),
        "transitions": lambda: transitions(video, cuts),
        "motion": lambda: motion(video, cuts, dur),
        "color": lambda: color(video, cuts, dur),
        "audio": lambda: audio(video, sents or {}, cuts) if info["has_audio"] else {"has_audio": False},
        "text": lambda: on_screen_text(video, words),
    }
    for name, fn in sections.items():
        try:
            out[name] = fn()
        except Exception as e:  # noqa: BLE001 - una sección que falla no tumba el resto
            out["errors"][name] = f"{type(e).__name__}: {e}"[:300]
    return out


def keyframe_times(m: dict[str, Any], cuts: list[float], duration: float, cap: int = 60) -> list[float]:
    """Fotogramas para la lectura de diseño: el hook a 2 fps, uno por plano y uno por rótulo."""
    times = [i * 0.5 for i in range(int(min(HOOK_S, duration) / 0.5) + 1)]
    edges = [0.0, *sorted(cuts), duration]
    times += [(a + b) / 2 for a, b in zip(edges, edges[1:], strict=False)]
    times += [e["t"] + 0.2 for e in (m.get("text") or {}).get("title_events", [])]
    uniq = sorted({round(min(max(t, 0.0), max(duration - 0.05, 0.0)), 2) for t in times})
    if len(uniq) > cap:
        step = len(uniq) / cap
        uniq = [uniq[int(i * step)] for i in range(cap)]
    return uniq
