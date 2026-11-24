"""Laboratorio de voz: lotes A/B de takes (texto × combinaciones de parámetros y semillas).

Un lote se ejecuta como VoiceBatchWorkflow: cada take es un job gen.voice (GPU) seguido de un job qa.voice
(medido). Todo queda en la rama `playground-<usuario>`:

    silver/_voicelab/<voice_id>/<batch_id>/batch.json        petición y takes (lo escribe la API)
    silver/_voicelab/<voice_id>/<batch_id>/<take>.qa.json    informe de QA de cada take
    silver/_voicelab/<voice_id>/<batch_id>/ratings.json      valoraciones de la persona
    silver/_voicelab/<voice_id>/draft.yaml                   borrador de léxico y presets (se publica como vN+1)

Puro: sin red ni almacenamiento (lo usan la API, el workflow y los tests).
"""

from __future__ import annotations

import itertools
import re

from pydantic import BaseModel, Field

from studio.voice.jobs import check_overrides

MAX_TAKES = 12
VOICELAB = "silver/_voicelab"


class TakeSpec(BaseModel):
    take_id: str                              # t01, t02...
    seed: int
    overrides: dict[str, float] = Field(default_factory=dict)
    tts: dict = Field(default_factory=dict)   # params del job gen.voice (de voice.jobs.tts_job)


class BatchRequest(BaseModel):
    voice_id: str
    version: int
    text: str
    function: str = "desarrollo"
    seeds: list[int] = Field(default_factory=lambda: [4242])
    grid: dict[str, list[float]] = Field(default_factory=dict)   # {"exaggeration": [0.4, 0.7], ...}


class BatchInput(BaseModel):
    batch_id: str
    voice_id: str
    version: int
    text: str
    language: str = "es"
    lexicon: dict[str, str] = Field(default_factory=dict)
    est_seconds: float | None = None
    branch: str
    project: str = "_voicelab"
    requested_by: str = ""
    takes: list[TakeSpec]


class TakeResult(BaseModel):
    take_id: str
    seed: int
    overrides: dict[str, float] = Field(default_factory=dict)
    status: str = "pending"                   # pending | generating | measuring | done | failed
    tts_job: str = ""
    qa_job: str = ""
    audio_path: str = ""
    qa: dict = Field(default_factory=dict)
    error: str = ""


class BatchSnapshot(BaseModel):
    batch_id: str
    voice_id: str
    version: int
    text: str
    status: str = "running"                   # running | done
    takes: list[TakeResult] = Field(default_factory=list)


def expand(grid: dict[str, list[float]], seeds: list[int]) -> list[tuple[int, dict[str, float]]]:
    """Todas las combinaciones de la rejilla por cada semilla (máximo MAX_TAKES)."""
    keys = sorted(grid)
    for k in keys:
        if not grid[k]:
            raise ValueError(f"La rejilla de '{k}' está vacía")
    combos = [dict(zip(keys, vals, strict=True)) for vals in itertools.product(*(grid[k] for k in keys))] or [{}]
    seeds = list(dict.fromkeys(seeds)) or [4242]
    out = [(s, check_overrides(c)) for s in seeds for c in combos]
    if len(out) > MAX_TAKES:
        raise ValueError(f"El lote tiene {len(out)} takes (máximo {MAX_TAKES}): reduce valores o semillas")
    return out


def batch_dir(voice_id: str, batch_id: str) -> str:
    return f"{VOICELAB}/{voice_id}/{batch_id}"


def draft_path(voice_id: str) -> str:
    return f"{VOICELAB}/{voice_id}/draft.yaml"


def playground_branch(user: str) -> str:
    """Rama de experimentos de una persona (nunca main ni una campaña)."""
    slug = re.sub(r"[^a-z0-9]+", "-", user.lower()).strip("-")[:40]
    if not slug:
        raise ValueError("Hace falta un nombre de usuario para el playground")
    return f"playground-{slug}"
