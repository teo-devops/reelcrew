"""Adaptador ffmpeg del timeline OTIO, sin NLE.

- `timeline.preview` (conform_otio_ffmpeg): borrador desde proxies para revisar el montaje en el cluster.
- `timeline.conform` (conform_master_ffmpeg, ADR-0009): acabado sin NLE. Desde los ORIGINALES de bronze, a
  calidad intermedia, y con las pistas de audio del OTIO mezcladas (voz en off, música, SFX) sobre el audio
  de los clips. El color y el loudness finales se aplican en `render.master` (gfx/composite.py).

Se usa la primera pista de vídeo; transiciones y stacks anidados no se materializan.
Ganancia por pista o por clip de audio: `metadata["studio"]["gain_db"]` (la fija el sound-designer).
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

import opentimelineio as otio
from temporalio import activity

from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult
from studio.platforms import platform_spec
from studio.timeline.otio_tools import clip_path, loads, media_paths, summarize


def _has_audio(path: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return bool(json.loads(out).get("streams"))


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def _video_stream(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return (json.loads(out).get("streams") or [{}])[0]


def _vf(w: int, h: int, fps: float, pix_fmt: str = "yuv420p", pre: str = "") -> str:
    # Rellena el encuadre destino (reencuadre centrado); el reencuadre fino es trabajo de la NLE.
    # `pre`: tone-map HDR -> SDR antes de escalar (originales de iPhone en HLG / Dolby Vision).
    return (f"{pre + ',' if pre else ''}scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={w}:{h},fps={fps},setsar=1,format={pix_fmt}")


_ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-ar", "48000", "-ac", "2"]
# Intermedio del acabado: H.264 10 bit 4:2:2 casi sin pérdida (CRF 10). Conserva gradientes sin banding con
# ~1/5 del peso de ProRes 422 HQ; la única compresión de entrega la hace render.master.
_MEZZ_PIX = "yuv422p10le"
_MEZZ = ["-c:v", "libx264", "-profile:v", "high422", "-preset", "medium", "-crf", "10", "-pix_fmt", _MEZZ_PIX,
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2"]


def _gain(obj: otio.core.SerializableObject) -> float:
    return float((obj.metadata.get("studio") or {}).get("gain_db", 0) or 0)


DIALOGUE_BUSES = {"dia", "dx", "dialogue", "dialogo", "diálogo"}


def replaces_base_audio(tl: otio.schema.Timeline) -> bool:
    """¿Alguna pista de audio es el diálogo ya procesado (bus DIA) que SUSTITUYE al audio de cámara de los clips?
    Si no, las pistas se suman al directo (p. ej. una voz en off sobre el sonido de cámara)."""
    for track in tl.audio_tracks():
        st = track.metadata.get("studio") or {}
        if st.get("replaces_base") or str(st.get("bus", "")).strip().lower() in DIALOGUE_BUSES:
            return True
    return False


def timeline_fps(tl: otio.schema.Timeline, allowed: list[float]) -> float:
    """El ritmo del montaje si la plataforma lo admite; si no, el admitido más cercano (30 si no hay clips)."""
    rate = next((c.source_range.duration.rate for c in tl.find_clips() if c.source_range), None)
    if not rate:
        return 30 if 30 in allowed else allowed[0]
    return min(allowed, key=lambda f: (abs(f - rate), -f))


def mix_audio_tracks(tl: otio.schema.Timeline, resolver: Callable[[str], Path], base: Path, out: Path,
                     prefer_source: bool = False) -> Path:
    """Mezcla las pistas de audio del OTIO sobre el audio de `base` (el de los clips). Sin pistas, devuelve base.
    Si una pista es el bus de diálogo (`replaces_base_audio`), el audio de cámara no entra: si no, la voz
    saldría duplicada (directo + procesada) y la mezcla subiría de nivel."""
    keep_base = not replaces_base_audio(tl)
    inputs, chain, labels = ["-i", str(base)], [], (["[0:a]"] if keep_base else [])
    for track in tl.audio_tracks():
        for item in track:
            if not isinstance(item, otio.schema.Clip) or not (p := clip_path(item, prefer_source)):
                continue
            at_ms = round(track.range_of_child(item).start_time.to_seconds() * 1000)
            sr = item.source_range
            inputs += ["-ss", f"{sr.start_time.to_seconds()}", "-t", f"{sr.duration.to_seconds()}",
                       "-i", str(resolver(p))]
            n = inputs.count("-i") - 1          # índice ffmpeg de la entrada recién añadida (0 = base)
            chain.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,"
                         f"volume={_gain(track) + _gain(item)}dB,adelay={at_ms}|{at_ms}[a{n}]")
            labels.append(f"[a{n}]")
    if keep_base and len(labels) == 1:
        return base
    if not labels:
        return base
    # duración = la del vídeo base: sin el audio de cámara en la mezcla, se recorta/rellena a esa duración
    dur = _duration(base)
    chain.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
                 f"apad,atrim=0:{dur}[aout]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chain),
                    "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
                    "-movflags", "+faststart", str(out)], check=True, capture_output=True)
    return out


def conform_local(tl: otio.schema.Timeline, resolver: Callable[[str], Path], out: Path,
                  width: int, height: int, fps: float, workdir: Path, *, prefer_source: bool = False,
                  enc: list[str] | None = None) -> Path:
    enc = enc or _ENC
    tracks = tl.video_tracks()
    if not tracks:
        raise ValueError("El timeline no tiene pistas de vídeo")
    segs: list[Path] = []
    for i, item in enumerate(tracks[0]):
        seg = workdir / f"seg_{i:04d}.mp4"
        pix = _MEZZ_PIX if enc is _MEZZ else "yuv420p"
        dur = item.source_range.duration.to_seconds() if item.source_range else item.duration().to_seconds()
        if isinstance(item, otio.schema.Gap):
            cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d={dur}",
                   "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-vf", f"format={pix}", "-t", f"{dur}",
                   *enc, str(seg)]
        elif isinstance(item, otio.schema.Clip):
            p = clip_path(item, prefer_source)
            if not p:
                raise ValueError(f"Clip '{item.name}' sin media_reference.target_url")
            src = resolver(p)
            start = item.source_range.start_time.to_seconds()
            cmd = ["ffmpeg", "-y", "-ss", f"{start}", "-t", f"{dur}", "-i", str(src)]
            if _has_audio(src):
                cmd += ["-map", "0:v:0", "-map", "0:a:0"]
            else:
                cmd += ["-f", "lavfi", "-t", f"{dur}", "-i", "anullsrc=r=48000:cl=stereo",
                        "-map", "0:v:0", "-map", "1:a:0"]
            from studio.gfx.composite import sdr_filter
            cmd += ["-vf", _vf(width, height, fps, pix, sdr_filter(_video_stream(src))), *enc, "-t", f"{dur}",
                    str(seg)]
        else:
            continue  # transiciones/stacks anidados: se resuelven en la NLE
        subprocess.run(cmd, check=True, capture_output=True)
        segs.append(seg)
    lst = workdir / "concat.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segs), encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(out)], check=True, capture_output=True)
    return out


def conform_size(spec: dict, source_widths: list[int]) -> tuple[int, int]:
    """Resolución del conform final: la MAYOR de las redes con el mismo aspecto que el material aguanta (sin
    ampliar). Así un mismo montaje sirve a todas las redes del vídeo (Reels 1440, TikTok 1080…) y cada master
    escala desde ahí."""
    from studio.platforms import platforms, target_platforms

    own = tuple(spec["resolution"])
    same = {tuple(platforms()[k]["resolution"]) for k in target_platforms()
            if platforms()[k].get("aspect") == spec.get("aspect") and platforms()[k].get("resolution")}
    limit = min(source_widths) if source_widths else own[0]
    fits = [r for r in same | {own} if r[0] <= max(limit, own[0])]
    return max(fits, key=lambda r: r[0] * r[1]) if fits else own


def conform_key(otio_text: str, w: int, h: int, fps: float) -> str:
    """Huella del conform: mismo montaje, tamaño, ritmo y codificación = mismo fichero (se reutiliza)."""
    import hashlib

    h_ = hashlib.sha256()
    for part in (otio_text, f"{w}x{h}@{fps:g}", " ".join(_MEZZ)):
        h_.update(part.encode("utf-8"))
    return h_.hexdigest()[:16]


def _conform_job(job: CapabilityJob, *, final: bool) -> CapabilityResult:
    p = job.params
    spec = platform_spec(p["platform"])
    w, h = spec["resolution"]
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        def resolver(path: str) -> Path:
            dst = work / "media" / path
            if not dst.exists():
                activity.heartbeat(path)
                store.get_file(AssetRef(layer=layer_of(path), path=path, branch=job.branch), dst)
            return dst

        otio_text = resolver(p["otio_path"]).read_text(encoding="utf-8")
        tl = loads(otio_text)
        fps = timeline_fps(tl, list(spec["fps"]))     # los cortes del OTIO caen en fotogramas exactos
        reused = ""
        if final:   # originales de bronze, calidad intermedia y pistas de audio mezcladas
            widths = [int(_video_stream(resolver(x)).get("width") or 0) for x in media_paths(tl, prefer_source=True)]
            w, h = conform_size(spec, [x for x in widths if x])
            cache = f"silver/{p['out_path'].split('/')[1]}/_conform/{conform_key(otio_text, w, h, fps)}.mp4"
            if store.exists(cache, job.branch):       # otro entregable del vídeo ya conformó este montaje
                activity.heartbeat(f"reutiliza {cache}")
                out = store.get_file(AssetRef(layer=layer_of(cache), path=cache, branch=job.branch), work / "c.mp4")
                reused = cache
            else:
                video = conform_local(tl, resolver, work / "video.mp4", w, h, fps, work, prefer_source=True,
                                      enc=_MEZZ)
                out = mix_audio_tracks(tl, resolver, video, work / "conform.mp4", prefer_source=True)
                store.put_file(out, cache, job.branch, "video", {"otio": p["otio_path"], "size": f"{w}x{h}"})
        else:
            out = conform_local(tl, resolver, work / "preview.mp4", w, h, fps, work)
        ref = store.put_file(out, p["out_path"], job.branch, "video",
                             {"otio": p["otio_path"], "draft": not final, "platform": p["platform"],
                              "size": f"{w}x{h}", **({"reused": reused} if reused else {})})
        store.commit(job.branch, f"[{job.requested_by}] {'conform' if final else 'preview'} {p['otio_path']}",
                     {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "ffmpeg",
                            ok=True, outputs=[ref],
                            detail={**summarize(tl), "size": [w, h], **({"reused": reused} if reused else {})})


@activity.defn
def conform_otio_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    """timeline.preview: borrador desde proxies (params: otio_path, platform, out_path)."""
    return _conform_job(job, final=False)


@activity.defn
def conform_master_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    """timeline.conform sin NLE: intermedio desde originales con el audio mezclado
    (params: otio_path, platform, out_path). Su salida es la `base_path` de render.master."""
    return _conform_job(job, final=True)
