"""Transcripción y escenas del material (capacidad `media.transcribe`, cola studio-media).

Lo que antes el data-wrangler hacía "a mano" (instalar faster-whisper en su pod y ejecutar el script de la
skill) pasa a ser una operación determinista y durable (regla 3):
- transcript.json: faster-whisper con timestamps por palabra, el formato de `silver-enrichment`
  {"language", "duration", "segments": [{start, end, text, words: [{start, end, word}]}]}
- scenes.json: cortes de plano con PySceneDetect (ContentDetector) {"scenes": [{start, end}]}
Necesita el extra `enrich` (la imagen lo instala). El modelo se elige con STUDIO_WHISPER_MODEL.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from temporalio import activity

from studio.edge.inputs import fetch_input
from studio.medallion.store import MediaStore
from studio.models import CapabilityJob, CapabilityResult

DEFAULT_MODEL = os.environ.get("STUDIO_WHISPER_MODEL", "large-v3")


def transcribe(media_file: Path, language: str = "", model: str = DEFAULT_MODEL) -> dict[str, Any]:
    from studio.voice.qa import _model  # misma caché de modelos que qa.voice

    segments, info = _model(model).transcribe(str(media_file), language=language or None,
                                              word_timestamps=True, vad_filter=True)
    segs = []
    for s in segments:
        activity.heartbeat(f"{s.end:.0f}s")
        segs.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(),
                     "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word}
                               for w in (s.words or [])]})
    return {"language": info.language, "duration": round(info.duration, 3), "model": model, "segments": segs}


def detect_scenes(video: Path, threshold: float = 27.0) -> dict[str, Any]:
    from scenedetect import ContentDetector, detect

    scenes = detect(str(video), ContentDetector(threshold=threshold))
    return {"detector": f"content:{threshold}",
            "scenes": [{"start": round(a.get_seconds(), 3), "end": round(b.get_seconds(), 3)} for a, b in scenes]}


@activity.defn
def transcribe_whisper(job: CapabilityJob) -> CapabilityResult:
    """params: asset_path (vídeo o audio en bronze/silver), out_dir (silver/...), language (es|en|""=auto),
    scenes (bool, por defecto True si es vídeo), model (opcional)."""
    p = job.params
    out_dir = str(p["out_dir"]).rstrip("/")
    if not out_dir.startswith("silver/"):
        raise ValueError("out_dir debe estar en silver/")
    path = str(p["asset_path"])
    is_video = Path(path).suffix.lower() in {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".mxf"}
    store = MediaStore()
    refs = []
    with tempfile.TemporaryDirectory() as tmp:
        src = fetch_input(store, path, job.branch, Path(tmp) / "in" / Path(path).name)
        activity.heartbeat("whisper")
        tr = transcribe(src, p.get("language", ""), p.get("model") or DEFAULT_MODEL)
        tr["source"] = path
        refs.append(store.put_json(tr, f"{out_dir}/transcript.json", job.branch))
        detail: dict[str, Any] = {"language": tr["language"], "duration_s": tr["duration"],
                                  "words": sum(len(s["words"]) for s in tr["segments"]),
                                  "text_preview": " ".join(s["text"] for s in tr["segments"])[:400]}
        if p.get("scenes", is_video) and is_video:
            activity.heartbeat("scenes")
            sc = detect_scenes(src)
            sc["source"] = path
            refs.append(store.put_json(sc, f"{out_dir}/scenes.json", job.branch))
            detail["scenes"] = len(sc["scenes"])
        store.commit(job.branch, f"[{job.requested_by}] transcripción de {path}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "whisper",
                            ok=True, outputs=refs, detail=detail)
