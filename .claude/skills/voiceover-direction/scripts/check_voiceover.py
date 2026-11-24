#!/usr/bin/env python3
"""QA de un bloque de locución: transcribe y compara con el texto esperado.

Uso: check_voiceover.py <audio> "<texto esperado>" [modelo whisper]
Sale con código 1 si el error de palabras supera el 5 % o hay silencios largos. Requiere el extra `enrich`.
La medida vive en studio.voice.qa (la misma que el job `qa.voice` que lanza el estudio de voz).
"""

import json
import sys
from pathlib import Path

from studio.voice.qa import measure_take


def main(audio: str, expected: str, model: str = "large-v3") -> int:
    report = measure_take(Path(audio), expected, model=model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
