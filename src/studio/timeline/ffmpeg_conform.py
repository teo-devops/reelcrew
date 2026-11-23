"""Adaptador ffmpeg: OTIO -> borrador mp4 (capacidad `timeline.preview`).

Permite revisar el montaje sin NLE ni workstation: el montador-agente itera en el cluster
y la NLE solo entra para el acabado. Solo usa la primera pista de vídeo y el audio de los clips
(la música/SFX finales son trabajo de acabado).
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
from studio.timeline.otio_tools import clip_path, loads, summarize


def _has_audio(path: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return bool(json.loads(out).get("streams"))


def _vf(w: int, h: int, fps: float) -> str:
    # Rellena el encuadre destino (reencuadre centrado); el reencuadre fino es trabajo de la NLE.
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},setsar=1,format=yuv420p"


_ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-ar", "48000", "-ac", "2"]


def conform_local(tl: otio.schema.Timeline, resolver: Callable[[str], Path], out: Path,
                  width: int, height: int, fps: float, workdir: Path) -> Path:
    tracks = tl.video_tracks()
    if not tracks:
        raise ValueError("El timeline no tiene pistas de vídeo")
    segs: list[Path] = []
    for i, item in enumerate(tracks[0]):
        seg = workdir / f"seg_{i:04d}.mp4"
        dur = item.source_range.duration.to_seconds() if item.source_range else item.duration().to_seconds()
        if isinstance(item, otio.schema.Gap):
            cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d={dur}",
                   "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{dur}", *_ENC, str(seg)]
        elif isinstance(item, otio.schema.Clip):
            p = clip_path(item)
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
            cmd += ["-vf", _vf(width, height, fps), *_ENC, "-t", f"{dur}", str(seg)]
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


@activity.defn
def conform_otio_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    p = job.params
    spec = platform_spec(p["platform"])
    w, h = spec["resolution"]
    fps = 30 if 30 in spec["fps"] else spec["fps"][0]
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        def resolver(path: str) -> Path:
            dst = work / "media" / path
            if not dst.exists():
                activity.heartbeat(path)
                store.get_file(AssetRef(layer=layer_of(path), path=path, branch=job.branch), dst)
            return dst

        tl = loads(resolver(p["otio_path"]).read_text(encoding="utf-8"))
        out = conform_local(tl, resolver, work / "preview.mp4", w, h, fps, work)
        ref = store.put_file(out, p["out_path"], job.branch, "video", {"otio": p["otio_path"], "draft": True})
        store.commit(job.branch, f"[{job.requested_by}] preview {p['otio_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "ffmpeg",
                            ok=True, outputs=[ref], detail=summarize(tl))
