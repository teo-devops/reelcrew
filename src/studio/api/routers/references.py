"""Referencias de estilo (ADR-0012): subir un vídeo de referencia, analizarlo y compararlo.

    bronze/_references/{ref}/{fichero}      el vídeo (inmutable)
    silver/_references/{ref}/…              medidas, hojas, style.json, STYLE.md
    silver/_benchmarks/{título}/…           comparaciones de varias referencias
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from studio.api.deps import current_user, store, with_preview_urls
from studio.api.uploads import received

router = APIRouter(prefix="/references", tags=["referencias"])
User = Annotated[str, Depends(current_user)]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _video_of(s: Any, ref_id: str) -> str:
    from studio.benchmark.library import BRANCH, BRONZE

    vids = [p for p in s.list(f"{BRONZE}/{ref_id}/", BRANCH) if p.lower().endswith((".mp4", ".mov", ".webm"))]
    if not vids:
        raise HTTPException(404, f"Referencia desconocida: {ref_id}")
    return sorted(vids)[0]


def _card(s: Any, ref_id: str) -> dict[str, Any]:
    from studio.benchmark.library import load_meta, load_style

    style = load_style(s, ref_id)
    m = (style or {}).get("measured") or {}
    p = (style or {}).get("interpreted") or {}
    sub = (m.get("text") or {}).get("subtitles") or {}
    meta = load_meta(s, ref_id)
    return {"ref_id": ref_id, "video": _video_of(s, ref_id), "name": meta["name"], "note": meta["note"],
            "archived": meta["archived"], "measured": style is not None, "analyzed": bool(p),
            "summary": p.get("summary", ""), "tone": p.get("tone", ""), "energy": p.get("energy", ""),
            "duration_s": (m.get("format") or {}).get("duration"), "asl_s": (m.get("rhythm") or {}).get("asl_s"),
            "wpm": (m.get("speech") or {}).get("wpm"), "subtitles": bool(sub.get("count")),
            "palette": [c["hex"] for c in (m.get("color") or {}).get("palette", [])][:6]}


@router.get("")
async def list_references(archived: bool = False) -> list[dict[str, Any]]:
    """Las referencias activas (o, con archived=true, las archivadas)."""
    from studio.benchmark.library import list_refs
    from studio.orchestrator.references import reference_status

    def load() -> list[dict[str, Any]]:
        s = store()
        return [c for r in list_refs(s) if (c := _card(s, r))["archived"] == archived]
    try:
        cards = await asyncio.to_thread(load)
        sts = await asyncio.gather(*(reference_status(c["ref_id"]) for c in cards))
        return [{**c, "stage": st.stage if st else ""} for c, st in zip(cards, sts, strict=True)]
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - lakeFS caído
        raise HTTPException(503, f"No se pudieron leer las referencias: {e}") from e


@router.post("")
async def upload_reference(user: User, file: Annotated[UploadFile, File()], name: Annotated[str, Form()],
                           note: Annotated[str, Form()] = "") -> dict[str, Any]:
    """Sube un vídeo de referencia y lanza su análisis (minutos). `name`: cómo lo llamas (creador, campaña…)."""
    from studio.benchmark.library import BRANCH, BRONZE, save_meta
    from studio.orchestrator.references import start_reference

    base = _slug(name)
    if len(base) < 2:
        raise HTTPException(422, "Ponle un nombre (letras o números) a la referencia")
    with received(file, "video") as up:
        digest = hashlib.sha256(up.path.read_bytes()).hexdigest()[:6]
        ref_id = f"{base}-{digest}"
        dest = f"{BRONZE}/{ref_id}/{Path(up.name).stem}.{up.type}"

        def put() -> None:
            s = store()
            if not s.exists(dest, BRANCH):
                s.put_file(up.path, dest, BRANCH, "video", {"uploaded_by": user, "note": note[:500]})
                s.commit(BRANCH, f"referencia {ref_id} por {user}", {"by": user})
                save_meta(s, ref_id, {"name": name.strip()[:80], "note": note[:1000], "uploaded_by": user}, user)
        try:
            await asyncio.to_thread(put)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"No se pudo guardar en el lago: {e}") from e
    wid = await start_reference(ref_id, dest, note=note[:1000], requested_by=user)
    return {"ref_id": ref_id, "video": dest, "workflow_id": wid}


@router.get("/benchmarks")
async def benchmarks() -> list[dict[str, Any]]:
    """Comparaciones guardadas (silver/_benchmarks), para volver a verlas."""
    from studio.benchmark.library import list_benchmarks

    try:
        return await asyncio.to_thread(list_benchmarks, store())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudieron leer las comparaciones: {e}") from e


@router.get("/{ref_id}")
async def reference_detail(ref_id: str) -> dict[str, Any]:
    """La ficha: medidas, lectura de diseño, STYLE.md, hojas de fotogramas (con URL) y el estado del análisis."""
    from studio.benchmark.library import load_style, load_style_md, ref_dir
    from studio.orchestrator.references import reference_status

    def load() -> dict[str, Any]:
        s = store()
        try:
            base = ref_dir(ref_id)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e
        style = load_style(s, ref_id)
        sheets = [{"layer": "silver", "path": p, "branch": "main", "kind": "image"}
                  for p in sorted(s.list(f"{base}/sheets/", "main")) if p.endswith(".jpg")]
        card = _card(s, ref_id)
        video = {"layer": "bronze", "path": card["video"], "branch": "main", "kind": "video"}
        return {**card, "style": style, "style_md": load_style_md(s, ref_id), "sheets": sheets,
                "video_asset": video}

    data = await asyncio.to_thread(load)
    st = await reference_status(ref_id)
    data["status"] = st.model_dump(mode="json") if st else None
    data["stage"] = st.stage if st else ""
    return await asyncio.to_thread(with_preview_urls, data)


class ReferencePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=1000)
    archived: bool | None = None


@router.patch("/{ref_id}")
async def update_reference(ref_id: str, body: ReferencePatch, user: User) -> dict[str, Any]:
    """Renombrar, cambiar la nota o archivar/restaurar. Archivar la saca de la biblioteca y de los selectores; el
    vídeo y su análisis siguen en el lago (bronze es inmutable)."""
    from studio.benchmark.library import load_meta, save_meta

    def go() -> dict[str, Any]:
        s = store()
        _video_of(s, ref_id)                                   # 404 si no existe
        meta = load_meta(s, ref_id)
        meta.update(body.model_dump(exclude_none=True))
        if body.name is not None:
            meta["name"] = body.name.strip()
        return save_meta(s, ref_id, meta, user)
    try:
        return await asyncio.to_thread(go)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudo guardar en el lago: {e}") from e


@router.post("/{ref_id}/analyze")
async def reanalyze(ref_id: str, user: User) -> dict[str, Any]:
    from studio.orchestrator.references import start_reference

    video = await asyncio.to_thread(_video_of, store(), ref_id)
    try:
        wid = await start_reference(ref_id, video, requested_by=user)
    except Exception as e:  # noqa: BLE001 - ya hay un análisis en marcha
        raise HTTPException(409, f"No se pudo lanzar el análisis: {e}") from e
    return {"ref_id": ref_id, "workflow_id": wid}


class CompareRequest(BaseModel):
    ref_ids: list[str] = Field(min_length=2, max_length=20)
    title: str = Field(min_length=2, max_length=80)


@router.post("/compare")
async def compare_refs(body: CompareRequest, user: User) -> dict[str, Any]:
    from studio.benchmark.compare import save_benchmark

    try:
        return await asyncio.to_thread(save_benchmark, store(), body.ref_ids, body.title)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
