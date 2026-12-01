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
    from studio.benchmark.library import load_style

    style = load_style(s, ref_id)
    m = (style or {}).get("measured") or {}
    p = (style or {}).get("interpreted") or {}
    sub = (m.get("text") or {}).get("subtitles") or {}
    return {"ref_id": ref_id, "video": _video_of(s, ref_id), "analyzed": style is not None,
            "summary": p.get("summary", ""), "tone": p.get("tone", ""), "energy": p.get("energy", ""),
            "duration_s": (m.get("format") or {}).get("duration"), "asl_s": (m.get("rhythm") or {}).get("asl_s"),
            "wpm": (m.get("speech") or {}).get("wpm"), "subtitles": bool(sub.get("count")),
            "palette": [c["hex"] for c in (m.get("color") or {}).get("palette", [])][:6]}


@router.get("")
async def list_references() -> list[dict[str, Any]]:
    from studio.benchmark.library import list_refs

    def load() -> list[dict[str, Any]]:
        s = store()
        return [_card(s, r) for r in list_refs(s)]
    try:
        return await asyncio.to_thread(load)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - lakeFS caído
        raise HTTPException(503, f"No se pudieron leer las referencias: {e}") from e


@router.post("")
async def upload_reference(user: User, file: Annotated[UploadFile, File()], name: Annotated[str, Form()],
                           note: Annotated[str, Form()] = "") -> dict[str, Any]:
    """Sube un vídeo de referencia y lanza su análisis (minutos). `name`: cómo lo llamas (creador, campaña…)."""
    from studio.benchmark.library import BRANCH, BRONZE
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
        try:
            await asyncio.to_thread(put)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(503, f"No se pudo guardar en el lago: {e}") from e
    wid = await start_reference(ref_id, dest, note=note[:1000], requested_by=user)
    return {"ref_id": ref_id, "video": dest, "workflow_id": wid}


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
        return {**_card(s, ref_id), "style": style, "style_md": load_style_md(s, ref_id), "sheets": sheets}

    data = await asyncio.to_thread(load)
    st = await reference_status(ref_id)
    data["status"] = st.model_dump(mode="json") if st else None
    return await asyncio.to_thread(with_preview_urls, data)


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
