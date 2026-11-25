"""De un bloque de guion a los parámetros de un job gen.voice (plantillas voice_tts / voice_convert).

Puro: no toca red ni almacenamiento. Lo usan el MCP `capabilities` y los tests.
"""

from __future__ import annotations

import zlib
from typing import Any

from studio.voice.library import VoiceProfile
from studio.voice.script import MAX_BLOCK_SECONDS, estimate_seconds

# Modelo de la plantilla por acento. Los finetunes de un solo idioma pronuncian mejor que el general.
MODEL_BY_ACCENT = {
    "es-ES": "chatterbox-multilingual-es-es",
    "es-LATAM": "chatterbox-multilingual-es-mx-latam",
    "es-MX": "chatterbox-multilingual-es-mx-latam",
    "pt-BR": "chatterbox-multilingual-pt-br",
    "pt-PT": "chatterbox-multilingual-pt-pt",
    # Inglés: el multilingüe general (instalado en la GPU). El acento US/UK lo pone la grabación de
    # referencia, no el modelo. Turbo (solo inglés) sería una mejora: ver tool-chatterbox.
    "en-US": "chatterbox",
    "en-GB": "chatterbox",
}
GENERAL_MODEL = "chatterbox"     # multilingüe general (23 idiomas)

# Acentos que admite el alta de voces -> idioma del texto y de la transcripción (Whisper)
ACCENTS: dict[str, str] = {"es-ES": "es", "es-LATAM": "es", "es-MX": "es", "en-US": "en", "en-GB": "en",
                           "pt-BR": "pt", "pt-PT": "pt"}


def seed_for(video_id: str) -> int:
    """Misma semilla en todos los bloques de un vídeo: mismo color de voz en todas las escenas."""
    return zlib.crc32(video_id.encode()) % 1_000_000 or 1


def output_name(video_id: str, index: int, function: str) -> str:
    return f"{video_id}_clip_{index:02d}_{function}"


TUNABLE = ("exaggeration", "cfg_weight", "temperature")
RANGES = {"exaggeration": (0.0, 2.0), "cfg_weight": (0.0, 1.0), "temperature": (0.05, 2.0)}


def check_overrides(overrides: dict[str, float]) -> dict[str, float]:
    """Solo los parámetros expresivos de la plantilla y dentro de su rango (el resto lo fija la voz)."""
    out: dict[str, float] = {}
    for k, v in overrides.items():
        if k not in RANGES:
            raise ValueError(f"Parámetro '{k}' no ajustable. Usa {list(TUNABLE)}")
        lo, hi = RANGES[k]
        if not lo <= float(v) <= hi:
            raise ValueError(f"{k}={v} fuera de rango [{lo}, {hi}]")
        out[k] = round(float(v), 3)
    return out


def tts_job(profile: VoiceProfile, text: str, *, video_id: str, index: int, function: str,
            seed: int | None = None, overrides: dict[str, float] | None = None,
            filename_prefix: str | None = None) -> dict[str, Any]:
    if estimate_seconds(text) > MAX_BLOCK_SECONDS * 1.2:
        raise ValueError(f"Bloque de ~{estimate_seconds(text)} s: divide el guion (máx. {MAX_BLOCK_SECONDS:.0f} s)")
    params = {"text": text, "language": profile.language,
              "model": MODEL_BY_ACCENT.get(profile.accent, GENERAL_MODEL),
              "seed": seed if seed is not None else seed_for(video_id),
              "filename_prefix": filename_prefix or output_name(video_id, index, function),
              **profile.preset(function), **check_overrides(overrides or {})}
    return {"template": "voice_tts", "params": params,
            "input_assets": {"reference_audio": profile.reference_path()}}


def convert_job(profile: VoiceProfile, source_audio_path: str, *, video_id: str, index: int,
                function: str) -> dict[str, Any]:
    params = {"filename_prefix": output_name(video_id, index, function)}
    return {"template": "voice_convert", "params": params,
            "input_assets": {"source_audio": source_audio_path, "reference_audio": profile.reference_path()}}
