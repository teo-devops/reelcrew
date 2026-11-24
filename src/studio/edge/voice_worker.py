"""Adaptadores de voz que no necesitan GPU (cola studio-media):

  qa_voice_whisper           qa.voice       transcribe un take y lo mide contra el texto (WER, silencios, LUFS)
  prepare_reference_ffmpeg   voice.prepare  deja una grabación lista para clonar (mono 44.1 kHz, 10-30 s, loudnorm)

La generación (gen.voice) sigue en la GPU (comfy_generate). Ambos leen y escriben en el medallón.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from temporalio import activity

from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult


def _get(store: MediaStore, path: str, branch: str, work: Path) -> Path:
    activity.heartbeat(path)
    return store.get_file(AssetRef(layer=layer_of(path), path=path, branch=branch), work / "in" / Path(path).name)


@activity.defn
def qa_voice_whisper(job: CapabilityJob) -> CapabilityResult:
    """params: audio_path, text, language (es), lexicon {término: pronunciación}, est_seconds, out_path (json)."""
    from studio.voice.qa import measure_take

    p = job.params
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        audio = _get(store, p["audio_path"], job.branch, Path(tmp))
        activity.heartbeat("whisper")
        report = measure_take(audio, p["text"], language=p.get("language", "es"), lexicon=p.get("lexicon") or {},
                              est_seconds=p.get("est_seconds"))
    report["audio_path"] = p["audio_path"]
    outputs = []
    if out := p.get("out_path"):
        outputs.append(store.put_json(report, out, job.branch))
        store.commit(job.branch, f"[{job.requested_by}] QA de voz {p['audio_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "whisper",
                            ok=True, outputs=outputs, detail=report)


@activity.defn
def prepare_reference_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    """params: source_path (audio en el lago), out_path (wav en silver), denoise, start_s, max_s."""
    from studio.voice.qa import REF_MAX_S, prepare_reference

    p = job.params
    if not p["out_path"].endswith(".wav") or layer_of(p["out_path"]).value != "silver":
        raise ValueError("out_path debe ser un .wav en silver (la versión nueva la publica la persona)")
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = _get(store, p["source_path"], job.branch, work)
        activity.heartbeat("ffmpeg")
        m = prepare_reference(src, work / "reference.wav", denoise=bool(p.get("denoise", True)),
                              start_s=float(p.get("start_s", 0)), max_s=float(p.get("max_s", REF_MAX_S)))
        ref = store.put_file(work / "reference.wav", p["out_path"], job.branch, "audio",
                             {"source": p["source_path"], **{k: str(v) for k, v in m.items()}})
        store.commit(job.branch, f"[{job.requested_by}] referencia preparada {p['out_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "ffmpeg",
                            ok=True, outputs=[ref], detail=m)


VOICE_MEDIA_ACTIVITIES = (qa_voice_whisper, prepare_reference_ffmpeg)
