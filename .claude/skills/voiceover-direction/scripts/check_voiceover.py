#!/usr/bin/env python3
"""QA de un bloque de locución: transcribe y compara con el texto esperado.

Uso: check_voiceover.py <audio> "<texto esperado>" [modelo whisper]
Sale con código 1 si el error de palabras supera el 5 % o hay silencios largos. Requiere el extra `enrich`.
"""

import json
import re
import sys
import unicodedata

from faster_whisper import WhisperModel

MAX_WER = 0.05
MAX_GAP_S = 1.2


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


def main(audio: str, expected: str, model: str = "large-v3") -> int:
    m = WhisperModel(model, device="auto", compute_type="auto")
    segments, info = m.transcribe(audio, language="es", word_timestamps=True)
    ws = [w for s in segments for w in (s.words or [])]
    heard = " ".join(w.word.strip() for w in ws)
    gaps = [round(b.start - a.end, 2) for a, b in zip(ws, ws[1:], strict=False) if b.start - a.end > MAX_GAP_S]
    score = wer(words(expected), words(heard))
    report = {"duration_s": round(info.duration, 2), "wer": round(score, 3), "long_gaps_s": gaps,
              "heard": heard, "passed": score <= MAX_WER and not gaps}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
