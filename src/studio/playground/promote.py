"""Promover salidas del Playground a una campaña.

Copia los ficheros elegidos de `playground-<usuario>` a la rama de la campaña (`campaign-<id>`), en
silver/<campaña>/<video_id>/playground/<run_id>/, con la procedencia en metadatos, y hace commit allí.
Nunca toca main ni bronze (reglas 1 y 2): desde la campaña, el material sigue el flujo normal (QA y gates).
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from studio.medallion.layers import campaign_branch, kind_of, layer_of, slug
from studio.models import AssetRef, Layer


def promote(store: Any, *, source_branch: str, paths: list[str], campaign_id: str, video_id: str, run_id: str,
            by: str, provenance: dict[str, Any]) -> list[AssetRef]:
    if not paths:
        raise ValueError("Elige al menos un fichero para promover")
    if not video_id or not slug(video_id):
        raise ValueError("Indica el vídeo de la campaña al que va el material")
    dest_branch = campaign_branch(campaign_id)
    base = f"{Layer.SILVER}/{slug(campaign_id)}/{slug(video_id)}/playground/{run_id}"
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for path in paths:
            if layer_of(path) is not Layer.SILVER or not path.startswith("silver/_playground/"):
                raise ValueError(f"Solo se promueven salidas del playground: {path}")
            local = store.get_file(AssetRef(layer=Layer.SILVER, path=path, branch=source_branch),
                                   Path(tmp) / Path(path).name)
            meta = {"promoted_by": by, "from_branch": source_branch, "from_path": path,
                    **{k: str(v) for k, v in provenance.items()}}
            out.append(store.put_file(local, f"{base}/{Path(path).name}", dest_branch, kind_of(path), meta))
    store.commit(dest_branch, f"[{by}] material del playground ({run_id}) para {video_id}",
                 {"from_branch": source_branch, "run": run_id})
    return out
