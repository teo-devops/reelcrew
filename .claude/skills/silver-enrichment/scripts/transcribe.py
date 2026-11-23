#!/usr/bin/env python3
"""Transcripción con timestamps por palabra (faster-whisper). Uso: transcribe.py audio.wav out.json [modelo]"""

import json
import sys

from faster_whisper import WhisperModel


def main(audio: str, out: str, model: str = "large-v3") -> None:
    m = WhisperModel(model, device="auto", compute_type="auto")
    segments, info = m.transcribe(audio, word_timestamps=True, vad_filter=True)
    data = {"language": info.language, "duration": info.duration, "segments": [
        {"start": s.start, "end": s.end, "text": s.text.strip(),
         "words": [{"start": w.start, "end": w.end, "word": w.word} for w in (s.words or [])]}
        for s in segments]}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main(*sys.argv[1:])
