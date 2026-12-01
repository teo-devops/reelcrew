"""Referencias de estilo en el lago (ADR-0012): bronze/_references/{ref}/ (el vídeo) y silver/_references/{ref}/
(medidas, hojas, style.json, STYLE.md). Biblioteca del estudio: vive en main, como las voces y las marcas."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

from studio.medallion.layers import layer_of
from studio.models import AssetRef

BRONZE = "bronze/_references"
SILVER = "silver/_references"
REF_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
BRANCH = "main"


def ref_dir(ref_id: str) -> str:
    if not REF_ID.match(ref_id):
        raise ValueError(f"Id de referencia inválido: {ref_id!r}")
    return f"{SILVER}/{ref_id}"


def _read(store: Any, path: str) -> str | None:
    if not store.exists(path, BRANCH):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        return store.get_file(AssetRef(layer=layer_of(path), path=path, branch=BRANCH),
                              Path(tmp) / Path(path).name).read_text(encoding="utf-8")


def load_style(store: Any, ref_id: str) -> dict[str, Any] | None:
    raw = _read(store, f"{ref_dir(ref_id)}/style.json")
    return json.loads(raw) if raw else None


def load_style_md(store: Any, ref_id: str) -> str:
    return _read(store, f"{ref_dir(ref_id)}/STYLE.md") or ""


def list_refs(store: Any) -> list[str]:
    ids = {p.split("/")[2] for p in store.list(f"{BRONZE}/", BRANCH, 2000) if p.count("/") >= 3}
    return sorted(i for i in ids if REF_ID.match(i))
