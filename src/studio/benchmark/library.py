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
    """La ficha: style.json (medido + interpretado) o, si la lectura de diseño aún no está (o falló), solo lo
    medido (`interpreted` None). Lo medido no depende del modelo: sirve igual para aplicar, comparar y QA."""
    raw = _read(store, f"{ref_dir(ref_id)}/style.json")
    if raw:
        return json.loads(raw)
    measured = _read(store, f"{ref_dir(ref_id)}/measures.json")
    return {"ref_id": ref_id, "measured": json.loads(measured), "interpreted": None} if measured else None


def load_meta(store: Any, ref_id: str) -> dict[str, Any]:
    """Nombre visible, nota y si está archivada (meta.json; lo que edita la persona)."""
    raw = _read(store, f"{ref_dir(ref_id)}/meta.json")
    meta = json.loads(raw) if raw else {}
    return {"name": meta.get("name") or ref_id, "note": meta.get("note", ""), "archived": bool(meta.get("archived")),
            "uploaded_by": meta.get("uploaded_by", "")}


def save_meta(store: Any, ref_id: str, meta: dict[str, Any], by: str) -> dict[str, Any]:
    store.put_json(meta, f"{ref_dir(ref_id)}/meta.json", BRANCH)
    store.commit(BRANCH, f"referencia {ref_id}: ficha editada por {by}", {"by": by})
    return meta


def load_style_md(store: Any, ref_id: str) -> str:
    md = _read(store, f"{ref_dir(ref_id)}/STYLE.md")
    if md:
        return md
    from studio.benchmark.profile import style_md

    style = load_style(store, ref_id)
    return style_md(style) if style else ""


def list_benchmarks(store: Any) -> list[dict[str, Any]]:
    paths = [p for p in store.list("silver/_benchmarks/", BRANCH, 2000) if p.endswith("/benchmark.json")]
    return [json.loads(raw) | {"path": p.rsplit("/", 1)[0]} for p in sorted(paths) if (raw := _read(store, p))]


def list_refs(store: Any) -> list[str]:
    ids = {p.split("/")[2] for p in store.list(f"{BRONZE}/", BRANCH, 2000) if p.count("/") >= 3}
    return sorted(i for i in ids if REF_ID.match(i))
