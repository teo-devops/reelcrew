"""Preparar un lote A/B del laboratorio de voz (lo usan la API y el MCP `capabilities`).

Toca almacenamiento: carga la voz, pone al día la rama playground-<usuario> y deja batch.json. El lote lo
ejecuta después VoiceBatchWorkflow (Studio.start_voice_batch).
"""

from __future__ import annotations

import secrets
from typing import Any

from studio.playground.branch import ensure_playground
from studio.voice.jobs import tts_job
from studio.voice.library import FUNCTIONS, load_voice
from studio.voice.script import estimate_seconds, normalize
from studio.voice.takes import BatchInput, BatchRequest, TakeSpec, batch_dir, expand


def build_batch(store: Any, req: BatchRequest, user: str) -> BatchInput:
    if not req.text.strip():
        raise ValueError("Escribe el texto que debe decir la voz")
    if req.function not in FUNCTIONS:
        raise ValueError(f"function debe ser una de {list(FUNCTIONS)}")
    combos = expand(req.grid, req.seeds)
    batch_id = f"b{secrets.token_hex(4)}"
    p = load_voice(req.voice_id, store, req.version or None)
    branch = ensure_playground(store, user)
    spoken = normalize(req.text, p.lexicon, p.language)
    takes = []
    for i, (seed, ov) in enumerate(combos, 1):
        tid = f"t{i:02d}"
        spec = tts_job(p, spoken, video_id=batch_id, index=i, function=req.function, seed=seed, overrides=ov,
                       filename_prefix=f"{batch_id}_{tid}")
        voice = {"voice_id": req.voice_id, "version": p.version, "text": req.text}
        takes.append(TakeSpec(take_id=tid, seed=seed, overrides=ov,
                              tts={**spec, "input_asset_path": None, "voice": voice}))
    inp = BatchInput(batch_id=batch_id, voice_id=req.voice_id, version=p.version, text=req.text, language=p.language,
                     lexicon=p.lexicon, est_seconds=estimate_seconds(spoken), branch=branch, requested_by=user,
                     takes=takes)
    store.put_json({"request": req.model_dump(), "takes": [t.model_dump() for t in takes], "by": user},
                   f"{batch_dir(req.voice_id, batch_id)}/batch.json", branch)
    store.commit(branch, f"[{user}] lote A/B {req.voice_id} {batch_id}", {"voice_id": req.voice_id})
    return inp
