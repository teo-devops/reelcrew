"""Transcripción y escenas del material (capacidad `media.transcribe`, cola studio-media).

Lo que antes el data-wrangler hacía "a mano" (instalar faster-whisper en su pod y ejecutar el script de la
skill) pasa a ser una operación determinista y durable (regla 3):
- transcript.json: faster-whisper con timestamps por palabra, el formato de `silver-enrichment`
  {"language", "duration", "segments": [{start, end, text, words: [{start, end, word}]}]}
- scenes.json: cortes de plano con PySceneDetect (ContentDetector) {"scenes": [{start, end}]}
- sentences.json + transcript.md: la vista para modelos (frases con id, plano, pausas, muletillas, palabras
  dudosas; studio.transcript.view). Es lo que leen los agentes y con lo que se monta por frases (ADR-0011).
`vocabulary` (marca, productos, jerga) va a Whisper como hotwords y prompt inicial: acierta los nombres propios
en vez de corregirlos después con un glosario.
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


def brand_vocabulary(ref: Any, store: MediaStore) -> list[str]:
    """Vocabulario del brand kit fijado en el brief ({id, version}); sin kit o si no carga, ninguno."""
    if not ref:
        return []
    try:
        from studio.brand.library import load_kit
        from studio.gfx.brand import parse_ref

        kit_id, version = parse_ref(ref)
        return list(load_kit(kit_id, version or None, store).vocabulary)
    except Exception:  # noqa: BLE001 - un kit que no carga no impide transcribir
        return []


def whisper_hints(vocabulary: list[str] | None) -> dict[str, str]:
    """Vocabulario -> hotwords + initial_prompt de faster-whisper (vacío = sin pistas)."""
    vocab = [v.strip() for v in (vocabulary or []) if v and v.strip()]
    if not vocab:
        return {}
    unique = list(dict.fromkeys(vocab))[:60]          # Whisper solo mira ~224 tokens de prompt
    return {"hotwords": " ".join(unique), "initial_prompt": "Vocabulario: " + ", ".join(unique) + "."}


def transcribe(media_file: Path, language: str = "", model: str = DEFAULT_MODEL,
               vocabulary: list[str] | None = None) -> dict[str, Any]:
    from studio.voice.qa import _model  # misma caché de modelos que qa.voice

    hints = whisper_hints(vocabulary)
    segments, info = _model(model).transcribe(str(media_file), language=language or None,
                                              word_timestamps=True, vad_filter=True, **hints)
    segs = []
    for s in segments:
        activity.heartbeat(f"{s.end:.0f}s")
        segs.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(),
                     "no_speech_prob": round(float(getattr(s, "no_speech_prob", 0) or 0), 3),
                     "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word,
                                "probability": round(float(getattr(w, "probability", 1) or 0), 3)}
                               for w in (s.words or [])]})
    return {"language": info.language, "duration": round(info.duration, 3), "model": model,
            "vocabulary": list(dict.fromkeys(v for v in (vocabulary or []) if v)), "segments": segs}


def detect_scenes(video: Path, threshold: float = 27.0) -> dict[str, Any]:
    from scenedetect import ContentDetector, detect

    scenes = detect(str(video), ContentDetector(threshold=threshold))
    return {"detector": f"content:{threshold}",
            "scenes": [{"start": round(a.get_seconds(), 3), "end": round(b.get_seconds(), 3)} for a, b in scenes]}


@activity.defn
def transcribe_whisper(job: CapabilityJob) -> CapabilityResult:
    """params: asset_path (vídeo o audio en bronze/silver), out_dir (silver/...), language (es|en|""=auto),
    scenes (bool, por defecto True si es vídeo), model (opcional), vocabulary (lista: marca, productos, jerga),
    original (ruta del original en bronze si asset_path es su proxy)."""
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
        tr = transcribe(src, p.get("language", ""), p.get("model") or DEFAULT_MODEL,
                        [*brand_vocabulary(p.get("brand"), store), *(p.get("vocabulary") or [])])
        tr["source"] = path
        tr["original"] = p.get("original", "")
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
        from studio.transcript.view import sentences, transcript_md

        sents = sentences(tr, sc if p.get("scenes", is_video) and is_video else None)
        refs.append(store.put_json(sents, f"{out_dir}/sentences.json", job.branch))
        md = Path(tmp) / "transcript.md"
        md.write_text(transcript_md(sents), encoding="utf-8")
        refs.append(store.put_file(md, f"{out_dir}/transcript.md", job.branch, "transcript"))
        detail["sentences"] = len(sents["sentences"])
        detail["fillers"] = sum(bool(w.get("filler")) for s in sents["sentences"] for w in s["words"])
        store.commit(job.branch, f"[{job.requested_by}] transcripción de {path}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "whisper",
                            ok=True, outputs=refs, detail=detail)
