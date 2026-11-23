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
}
GENERAL_MODEL = "chatterbox"     # multilingüe general (23 idiomas)


def seed_for(video_id: str) -> int:
    """Misma semilla en todos los bloques de un vídeo: mismo color de voz en todas las escenas."""
    return zlib.crc32(video_id.encode()) % 1_000_000 or 1


def output_name(video_id: str, index: int, function: str) -> str:
    return f"{video_id}_clip_{index:02d}_{function}"


def tts_job(profile: VoiceProfile, text: str, *, video_id: str, index: int, function: str,
            seed: int | None = None) -> dict[str, Any]:
    if estimate_seconds(text) > MAX_BLOCK_SECONDS * 1.2:
        raise ValueError(f"Bloque de ~{estimate_seconds(text)} s: divide el guion (máx. {MAX_BLOCK_SECONDS:.0f} s)")
    params = {"text": text, "language": profile.language,
              "model": MODEL_BY_ACCENT.get(profile.accent, GENERAL_MODEL),
              "seed": seed if seed is not None else seed_for(video_id),
              "filename_prefix": output_name(video_id, index, function), **profile.preset(function)}
    return {"template": "voice_tts", "params": params,
            "input_assets": {"reference_audio": profile.reference_path()}}


def convert_job(profile: VoiceProfile, source_audio_path: str, *, video_id: str, index: int,
                function: str) -> dict[str, Any]:
    params = {"filename_prefix": output_name(video_id, index, function)}
    return {"template": "voice_convert", "params": params,
            "input_assets": {"source_audio": source_audio_path, "reference_audio": profile.reference_path()}}
