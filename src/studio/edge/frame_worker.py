"""Fotogramas del material (capacidad `media.frame`, cola studio-media).

Saca un PNG del vídeo en cada segundo pedido, al tamaño original. Sirve de imagen de partida para
rehacer o animar un plano con una plantilla imagen -> vídeo (p.ej. ltx_i2v) y para portadas.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from temporalio import activity

from studio.edge.inputs import fetch_input
from studio.medallion.store import MediaStore
from studio.models import CapabilityJob, CapabilityResult

MAX_FRAMES = 12


def extract_frames(video: Path, times_s: list[float], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for t in times_s:
        f = out_dir / f"frame_{t:08.3f}s.png".replace(".", "_", 1)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", str(video), "-frames:v", "1",
                        str(f)], check=True)
        if not f.exists():
            raise ValueError(f"No hay fotograma en {t} s (¿pasa del final del vídeo?)")
        files.append(f)
    return files


@activity.defn
def extract_frame_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    """params: asset_path (bronze/silver), times_s [segundos], out_dir (silver/...)."""
    p = job.params
    times = [float(t) for t in p.get("times_s") or [0]]
    if not 0 < len(times) <= MAX_FRAMES or any(t < 0 for t in times):
        raise ValueError(f"times_s: entre 1 y {MAX_FRAMES} segundos, no negativos")
    out_dir = str(p["out_dir"]).rstrip("/")
    if not out_dir.startswith("silver/"):
        raise ValueError("out_dir debe estar en silver/")
    store = MediaStore()
    refs = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = fetch_input(store, p["asset_path"], job.branch, work / "in" / Path(p["asset_path"]).name)
        for f in extract_frames(src, times, work / "out"):
            activity.heartbeat(f.name)
            refs.append(store.put_file(f, f"{out_dir}/{f.name}", job.branch, "image",
                                       {"source": p["asset_path"], "t_s": f.stem}))
        store.commit(job.branch, f"[{job.requested_by}] fotogramas de {p['asset_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "ffmpeg",
                            ok=True, outputs=refs, detail={"frames": len(refs)})
