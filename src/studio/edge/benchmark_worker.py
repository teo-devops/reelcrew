"""Benchmark de estilo (ADR-0012): medir una referencia (studio-media) y leer su diseño (studio-agents).

- `measure_reference_job` (media.benchmark): transcribe (Whisper), cortes (PySceneDetect), mide (measure.py) y
  saca hojas de fotogramas. Todo a `silver/_references/{ref}/`.
- `style_profile_job` (text.style): un rol creativo lee medidas + hojas + transcript.md y devuelve la línea de
  diseño (StyleProfile, solo cualitativo). Escribe style.json y STYLE.md.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from temporalio import activity

from studio.config import get_settings
from studio.edge.inputs import fetch_input
from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult


def _out_dir(p: dict[str, Any]) -> str:
    out = str(p["out_dir"]).rstrip("/")
    if not out.startswith("silver/"):
        raise ValueError("out_dir debe estar en silver/")
    return out


@activity.defn
def measure_reference_job(job: CapabilityJob) -> CapabilityResult:
    """params: video_path (bronze o silver), out_dir (silver/_references/{ref}), language ("" = detectar)."""
    from studio.benchmark.measure import keyframe_times, measure_video
    from studio.benchmark.profile import contact_sheets
    from studio.edge.transcribe_worker import DEFAULT_MODEL, detect_scenes, transcribe
    from studio.transcript.view import sentences, transcript_md

    p = job.params
    out = _out_dir(p)
    store = MediaStore()
    refs: list[AssetRef] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        video = fetch_input(store, p["video_path"], job.branch, work / "in" / Path(p["video_path"]).name)
        activity.heartbeat("transcripción")
        try:
            tr = transcribe(video, p.get("language", ""), DEFAULT_MODEL)
        except Exception:  # noqa: BLE001 - un vídeo sin voz se mide igual (ritmo, texto, color, movimiento)
            tr = {"language": p.get("language", ""), "duration": 0, "segments": []}
        tr["source"] = p["video_path"]
        activity.heartbeat("planos")
        scenes = detect_scenes(video)
        sents = sentences(tr, scenes)
        activity.heartbeat("medidas")
        m = measure_video(video, sents, scenes)
        cuts = [s["start"] for s in scenes.get("scenes", [])[1:]]
        sheets = contact_sheets(video, keyframe_times(m, cuts, m["format"]["duration"]), work / "sheets")
        md = work / "transcript.md"
        md.write_text(transcript_md(sents), encoding="utf-8")
        for name, data in (("measures.json", m), ("transcript.json", tr), ("scenes.json", scenes),
                           ("sentences.json", sents)):
            refs.append(store.put_json(data, f"{out}/{name}", job.branch))
        refs.append(store.put_file(md, f"{out}/transcript.md", job.branch, "transcript"))
        for s in sheets:
            refs.append(store.put_file(s, f"{out}/sheets/{s.name}", job.branch, "image"))
        store.commit(job.branch, f"[benchmark] medidas de {p['video_path']}", {"job": job.id})
    r = m.get("rhythm", {})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "local", ok=True,
                            outputs=refs, detail={"asl_s": r.get("asl_s"), "shots": r.get("shots"),
                                                  "subtitles": (m.get("text") or {}).get("subtitles", {}).get("count"),
                                                  "errors": m.get("errors", {}), "sheets": len(sheets)})


def _read_json(store: MediaStore, path: str, branch: str, dest: Path) -> Any:
    return json.loads(store.get_file(AssetRef(layer=layer_of(path), path=path, branch=branch), dest)
                      .read_text(encoding="utf-8"))


async def style_profile(job: CapabilityJob) -> CapabilityResult:
    """Cuerpo de text.style (la activity vive en orchestrator.activities, cola studio-agents)."""
    from studio.activity_feed import FeedContext
    from studio.agents.runtime import run_role
    from studio.benchmark.profile import prompt, style_doc, style_md
    from studio.models import Role, StyleProfile

    p = job.params
    out = _out_dir(p)
    ref_id = out.rstrip("/").rsplit("/", 1)[-1]
    store = MediaStore()
    work = get_settings().repo_root / ".work" / "benchmark" / ref_id      # el agente lee dentro del repo (Read)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        m = _read_json(store, f"{out}/measures.json", job.branch, work / "measures.json")
        md = store.get_file(AssetRef(layer=layer_of(f"{out}/transcript.md"), path=f"{out}/transcript.md",
                                     branch=job.branch), work / "transcript.md").read_text(encoding="utf-8")
        sheet_paths = sorted(x for x in store.list(f"{out}/sheets/", job.branch) if x.endswith(".jpg"))
        local = [store.get_file(AssetRef(layer=layer_of(x), path=x, branch=job.branch), work / Path(x).name)
                 for x in sheet_paths]
        prof, res = await run_role(Role.CREATIVE_DIRECTOR, prompt(m, md, local, p.get("note", "")), StyleProfile,
                                   feed=FeedContext(campaign_id=job.campaign_id or "_references",
                                                    role=Role.CREATIVE_DIRECTOR, task_id=f"style-{ref_id}"))
        doc = style_doc(ref_id, m, prof.model_dump(mode="json"), sheet_paths)  # type: ignore[union-attr]
        refs = [store.put_json(doc, f"{out}/style.json", job.branch)]
        f = work / "STYLE.md"
        f.write_text(style_md(doc), encoding="utf-8")
        refs.append(store.put_file(f, f"{out}/STYLE.md", job.branch, "other"))
        store.commit(job.branch, f"[benchmark] estilo de {ref_id}", {"job": job.id})
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return CapabilityResult(job_id=job.id, capability=job.capability, provider="claude", ok=True, outputs=refs,
                            detail={"summary": doc["interpreted"].get("summary", ""),
                                    "cost_usd": res.total_cost_usd or 0})
