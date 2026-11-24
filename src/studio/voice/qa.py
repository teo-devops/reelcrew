"""QA medido de voz (regla 3: se mide con herramientas, no "a ojo").

- `measure_take`: transcribe un take con faster-whisper y lo compara con el texto esperado (WER, silencios
  largos), más duración y loudness con ffmpeg. Es la lógica de la skill voiceover-direction
  (scripts/check_voiceover.py es ahora un envoltorio de esta función).
- `prepare_reference`: deja una grabación como referencia de clonado: mono, 44.1 kHz, 10-30 s de voz,
  sin silencios en los extremos, loudness normalizada y (opcional) ruido de fondo atenuado.
"""

from __future__ import annotations

import re
import subprocess
import unicodedata
import wave
from pathlib import Path
from typing import Any

MAX_WER = 0.05
MAX_GAP_S = 1.2
REF_MIN_S, REF_MAX_S = 10.0, 30.0
REF_RATE = 44100
REF_LUFS = -23.0


def words(text: str) -> list[str]:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.findall(r"[a-zñ0-9]+", t)


def wer(ref: list[str], hyp: list[str]) -> float:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1] / max(len(ref), 1)


_whisper: dict[str, Any] = {}


def _model(name: str) -> Any:
    if name not in _whisper:
        from faster_whisper import WhisperModel  # extra `enrich`: solo en la cola studio-media
        _whisper[name] = WhisperModel(name, device="auto", compute_type="auto")
    return _whisper[name]


def measure_take(audio: Path, expected_text: str, *, language: str = "es", lexicon: dict[str, str] | None = None,
                 model: str = "large-v3", est_seconds: float | None = None) -> dict[str, Any]:
    """Informe de QA de un take. `expected_text` es el texto que se pidió (antes del léxico): el léxico
    cambia cómo se escribe para el modelo, no lo que debe oírse."""
    from studio.medallion.media import loudness

    segments, info = _model(model).transcribe(str(audio), language=language, word_timestamps=True)
    ws = [w for s in segments for w in (s.words or [])]
    heard = " ".join(w.word.strip() for w in ws)
    gaps = [round(b.start - a.end, 2) for a, b in zip(ws, ws[1:], strict=False) if b.start - a.end > MAX_GAP_S]
    ref_words = words(expected_text)
    if lexicon:  # un término del léxico puede oírse como su pronunciación: se acepta cualquiera de las dos
        heard_words = words(heard)
        for term, spoken in lexicon.items():
            if words(spoken) and " ".join(words(spoken)) in " ".join(heard_words):
                ref_words = words(" ".join(ref_words).replace(" ".join(words(term)), " ".join(words(spoken))))
    score = wer(ref_words, words(heard))
    loud = loudness(audio)
    report: dict[str, Any] = {
        "duration_s": round(info.duration, 2), "wer": round(score, 3), "long_gaps_s": gaps, "heard": heard,
        "lufs": loud["integrated_lufs"], "true_peak_dbtp": loud["true_peak_dbtp"],
        "passed": score <= MAX_WER and not gaps,
    }
    if est_seconds:
        report["duration_ratio"] = round(info.duration / est_seconds, 2)
    return report


def check_reference(path: Path) -> list[str]:
    """Avisos sobre una referencia WAV (no bloquean: la calidad final se juzga escuchando)."""
    issues: list[str] = []
    try:
        with wave.open(str(path)) as w:
            secs = w.getnframes() / float(w.getframerate())
            if not REF_MIN_S <= secs <= REF_MAX_S:
                issues.append(f"dura {secs:.1f} s: lo ideal son 10-30 s de voz continua")
            if w.getframerate() < REF_RATE:
                issues.append(f"{w.getframerate()} Hz: usa 44.1 o 48 kHz")
            if w.getnchannels() != 1:
                issues.append(f"{w.getnchannels()} canales: mejor mono")
    except (wave.Error, EOFError) as e:
        issues.append(f"no se puede leer como WAV PCM ({e}); usa «Optimizar referencia» o exporta a WAV 16/24-bit")
    return issues


def reference_filter(denoise: bool = True) -> str:
    """Cadena ffmpeg de la referencia: recorta silencios de los extremos, quita graves y (opcional) ruido."""
    trim = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.2,"
            "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.2,areverse")
    parts = ["highpass=f=70", trim]
    if denoise:
        parts.append("afftdn=nf=-25")
    parts.append(f"loudnorm=I={REF_LUFS}:TP=-2:LRA=11")
    return ",".join(parts)


def prepare_reference(src: Path, dst: Path, *, denoise: bool = True, start_s: float = 0.0,
                      max_s: float = REF_MAX_S) -> dict[str, Any]:
    """Referencia lista para clonar (WAV 24-bit mono 44.1 kHz). Devuelve medidas y avisos."""
    from studio.medallion.media import loudness, probe

    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", "-ss", f"{max(start_s, 0):.3f}", "-i", str(src),
         "-af", reference_filter(denoise), "-t", f"{max_s:.3f}", "-ac", "1", "-ar", str(REF_RATE),
         "-c:a", "pcm_s24le", str(dst)],
        check=True, capture_output=True, text=True,
    )
    duration = float(probe(dst)["format"]["duration"])
    loud = loudness(dst)
    return {"duration_s": round(duration, 2), "lufs": loud["integrated_lufs"],
            "true_peak_dbtp": loud["true_peak_dbtp"], "sample_rate": REF_RATE, "channels": 1,
            "denoise": denoise, "warnings": check_reference(dst)}
