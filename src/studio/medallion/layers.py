"""Convenciones de rutas por capa. Una sola fuente de verdad para humanos y agentes.

bronze/{project}/{yyyy-mm-dd}/{device}/{original_filename}          (inmutable, write-once)
bronze/{project}/{yyyy-mm-dd}/{device}/{original_filename}.probe.json
bronze/_voices/{voice_id}/v{n}/reference.wav | consent.pdf | voice.yaml  (biblioteca de voces, inmutable)
silver/{project}/{asset_id}/proxy.mp4 | audio.wav | transcript.json | scenes.json | tags.json
silver/{project}/{asset_id}/genai/{run_id}/...                       (salidas ComfyUI no aprobadas)
gold/{campaign}/{deliverable_id}/v{n}/{platform}/master.mp4 | captions.srt | thumb.png | copy.json
gold/{campaign}/{deliverable_id}/v{n}/manifest.json
"""

from __future__ import annotations

import re
from datetime import date

from studio.models import Layer

_SAFE = re.compile(r"[^a-zA-Z0-9._-]+")


def slug(value: str) -> str:
    return _SAFE.sub("-", value.strip()).strip("-").lower()


def bronze_path(project: str, shoot_date: date, device: str, filename: str) -> str:
    return f"{Layer.BRONZE}/{slug(project)}/{shoot_date.isoformat()}/{slug(device)}/{filename}"


def voice_path(voice_id: str, version: int, name: str) -> str:
    """Biblioteca de voces: cada versión de una voz es inmutable (referencia nueva = versión nueva)."""
    return f"{Layer.BRONZE}/_voices/{slug(voice_id)}/v{version}/{name}"


def silver_path(project: str, asset_id: str, name: str) -> str:
    return f"{Layer.SILVER}/{slug(project)}/{asset_id}/{name}"


def gold_path(campaign: str, deliverable_id: str, version: int, platform: str, name: str) -> str:
    return f"{Layer.GOLD}/{slug(campaign)}/{deliverable_id}/v{version}/{platform}/{name}"


def gold_manifest_path(campaign: str, deliverable_id: str, version: int) -> str:
    return f"{Layer.GOLD}/{slug(campaign)}/{deliverable_id}/v{version}/manifest.json"


def layer_of(path: str) -> Layer:
    head = path.split("/", 1)[0]
    return Layer(head)


def campaign_branch(campaign_id: str) -> str:
    """Cada campaña trabaja en su propia rama de lakeFS: aislamiento total hasta la aprobación."""
    return f"campaign-{slug(campaign_id)}"


# Reglas de escritura: quién puede escribir en qué capa (lo aplica medallion-mcp).
WRITE_POLICY: dict[Layer, set[str]] = {
    Layer.BRONZE: {"data-wrangler"},
    Layer.SILVER: {
        "data-wrangler", "story-editor", "colorist", "sound-designer",
        "genai-artist", "voice-artist", "motion-designer", "social-strategist",
        "finishing-editor",   # OTIO de conform/versiones intermedias del acabado (los renders van por jobs)
        "interactive-finisher",   # sesión interactiva de acabado: registro de decisiones y fotogramas (ADR-0010)
    },
    Layer.GOLD: {"qa-supervisor"},   # solo se llega a gold pasando QA (+ gate humano)
}


def can_write(role: str, path: str) -> bool:
    return role in WRITE_POLICY[layer_of(path)]


# Tipo de fichero por extensión (lo que la web sabe previsualizar: vídeo, audio, imagen...).
KIND_BY_EXT = {
    "mov": "video", "mp4": "video", "mxf": "video", "webm": "video",
    "wav": "audio", "mp3": "audio", "flac": "audio", "m4a": "audio", "ogg": "audio",
    "jpg": "image", "jpeg": "image", "png": "image", "webp": "image", "svg": "image", "exr": "image",
    "json": "json", "yaml": "other", "pdf": "document",
    "ttf": "font", "otf": "font", "woff2": "font", "woff": "font",
}


def kind_of(path: str) -> str:
    return KIND_BY_EXT.get(path.rsplit(".", 1)[-1].lower(), "other")
