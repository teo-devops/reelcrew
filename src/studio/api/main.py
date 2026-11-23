"""API HTTP (FastAPI): puerta para la web de revisión, integraciones y automatizaciones."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from studio import telemetry
from studio.activity_feed import CHANNEL
from studio.agui import gates_event, state_snapshot, to_agui
from studio.config import get_settings
from studio.models import AssetRef, Brief
from studio.platforms import capabilities, platforms, provider_available

log = logging.getLogger("studio.api")
state: dict[str, Any] = {}
SNAPSHOT_EVERY_S = 10


@asynccontextmanager
async def lifespan(_: FastAPI):
    if "studio" not in state:          # los tests inyectan un Studio falso
        from studio.orchestrator.client import Studio
        telemetry.setup_tracing("studio-api")
        state["studio"] = await Studio.create()
    yield


app = FastAPI(title="Studio Agents API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().web_origins.split(",") if o],
                   allow_methods=["*"], allow_headers=["*"])


def studio() -> Any:
    return state["studio"]


class Decision(BaseModel):
    approved: bool
    notes: str = ""
    by: str = ""


# ------------------------------------------------------------------ básicos
@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


@app.get("/links")
async def links() -> dict:
    """Enlaces a las otras interfaces (cabecera de la web)."""
    s = get_settings()
    return {"temporal": s.temporal_ui_url, "lakefs": s.lakefs_ui_url,
            "langfuse": s.langfuse_url if telemetry.enabled(s) else "",
            "kitsu": s.kitsu_public_url if s.kitsu_url else ""}


@app.get("/platforms")
async def list_platforms() -> list[dict]:
    return [{"id": k, "aspect": v.get("aspect"), "resolution": v.get("resolution"),
             "ideal_duration_s": v.get("ideal_duration_s")} for k, v in sorted(platforms().items())]


@app.get("/assets")
async def list_assets(prefix: str = Query("bronze/", description="prefijo dentro de la capa"),
                      limit: int = Query(200, le=1000)) -> list[dict]:
    """Material ingestado (bronze en main) para elegir el de cada vídeo."""
    if not prefix.startswith("bronze/"):
        raise HTTPException(400, "Solo se puede listar bronze/ para formar un brief")
    from studio.medallion.store import MediaStore
    paths = await asyncio.to_thread(MediaStore().list, prefix, get_settings().lakefs_main_branch, limit)
    return [{"path": p, "kind": _kind(p)} for p in paths]


def _kind(path: str) -> str:
    ext = path.rsplit(".", 1)[-1].lower()
    return {"mov": "video", "mp4": "video", "mxf": "video", "wav": "audio", "mp3": "audio",
            "jpg": "image", "png": "image", "exr": "image"}.get(ext, "other")


# ------------------------------------------------------------------ campañas
@app.get("/campaigns")
async def list_campaigns(limit: int = Query(50, le=200)) -> list[dict]:
    return await studio().list_campaigns(limit=limit)


@app.post("/campaigns")
async def submit(brief: Brief) -> dict:
    for v in brief.effective_videos():
        unknown = set(v.platforms) - set(platforms())
        if unknown:
            raise HTTPException(422, f"Vídeo '{v.title}': plataformas desconocidas {sorted(unknown)}")
    caps = capabilities()
    for cap, prov in brief.generation_providers.items():
        spec = caps.get(cap, {}).get("providers", {}).get(prov)
        if spec is None:
            raise HTTPException(422, f"generation_providers: '{prov}' no es un proveedor de '{cap}'")
        if not provider_available(spec):
            raise HTTPException(422, f"generation_providers: '{prov}' no está configurado en esta instalación")
    return {"campaign_id": await studio().submit(brief)}


def _not_found(e: Exception) -> bool:
    from temporalio.service import RPCError, RPCStatusCode
    return isinstance(e, RPCError) and e.status == RPCStatusCode.NOT_FOUND


@app.get("/campaigns/{campaign_id}")
async def status(campaign_id: str) -> dict:
    try:
        return await studio().status(campaign_id)
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Campaña no encontrada: {campaign_id}") from e
        raise HTTPException(503, f"No se pudo consultar la campaña: {e}") from e


@app.get("/campaigns/{campaign_id}/gates")
async def gates(campaign_id: str, all: bool = False) -> dict:  # noqa: A002
    if not all:
        return {"pending": await studio().pending_gates(campaign_id)}
    return {"gates": [g.model_dump(mode="json") for g in await studio().gates(campaign_id)]}


# ------------------------------------------------------------------ gates
def _with_preview_urls(payload: Any) -> Any:
    """Añade `url` (presignada) a los outputs de vídeo/imagen para poder verlos en la web."""
    def walk(x: Any) -> Any:
        if isinstance(x, dict):
            x = {k: walk(v) for k, v in x.items()}
            if {"layer", "path"} <= x.keys() and x.get("kind") in ("video", "image"):
                try:
                    from studio.medallion.store import MediaStore
                    x["url"] = MediaStore().presigned_url(AssetRef.model_validate(x))
                except Exception:  # noqa: BLE001 - sin lakeFS se muestra solo la ruta
                    pass
            return x
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x
    return walk(payload)


@app.get("/gates/{gate_id}")
async def gate_detail(gate_id: str) -> dict:
    try:
        g = await studio().gate(gate_id)
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Gate no encontrado: {gate_id}") from e
        raise HTTPException(503, f"No se pudo consultar el gate: {e}") from e
    if g is None:
        raise HTTPException(404, f"Gate no encontrado: {gate_id}")
    g["payload"] = await asyncio.to_thread(_with_preview_urls, g["payload"])
    return g


@app.post("/gates/{gate_id}")
async def decide(gate_id: str, d: Decision, x_studio_user: str | None = Header(default=None)) -> dict:
    from studio.orchestrator.client import GateError
    try:
        await studio().decide(gate_id, d.approved, d.notes, d.by or x_studio_user or "human")
    except GateError as e:
        raise HTTPException(e.status, str(e)) from e
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Gate no encontrado: {gate_id}") from e
        raise HTTPException(503, f"No se pudo enviar la decisión: {e}") from e
    return {"ok": True}


# ------------------------------------------------------------------ actividad en vivo (AG-UI / SSE)
async def _notifications(campaign_id: str) -> AsyncIterator[dict | None]:
    """Eventos del feed de esta campaña; None cada SNAPSHOT_EVERY_S sin eventos (para refrescar estado)."""
    import psycopg

    async with await psycopg.AsyncConnection.connect(get_settings().database_url, autocommit=True) as conn:
        await conn.execute(f"LISTEN {CHANNEL}")
        while True:
            got = False
            async for n in conn.notifies(timeout=SNAPSHOT_EVERY_S):
                ev = json.loads(n.payload)
                if ev.get("campaign_id") == campaign_id:
                    got = True
                    yield ev
            if not got:
                yield None


@app.get("/campaigns/{campaign_id}/activity")
async def activity(campaign_id: str, request: Request) -> StreamingResponse:
    """Stream SSE con eventos AG-UI: lo que hace cada agente + snapshots de estado de la campaña."""
    from ag_ui.encoder import EventEncoder

    encoder = EventEncoder(accept=request.headers.get("accept"))

    async def snapshot() -> AsyncIterator[str]:
        st = await studio().status(campaign_id)
        yield encoder.encode(state_snapshot(st))
        yield encoder.encode(gates_event(await studio().pending_gates(campaign_id, status=st)))

    async def stream() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        try:
            async for chunk in snapshot():
                yield chunk
            last = loop.time()
            async for ev in _notifications(campaign_id):
                if await request.is_disconnected():
                    break
                for e in to_agui(ev) if ev else []:
                    yield encoder.encode(e)
                # Estado como mucho cada SNAPSHOT_EVERY_S, haya o no actividad de agentes
                if loop.time() - last >= SNAPSHOT_EVERY_S:
                    async for chunk in snapshot():
                        yield chunk
                    last = loop.time()
        except Exception as e:  # noqa: BLE001
            log.warning("stream de actividad %s cortado: %s", campaign_id, e)

    return StreamingResponse(stream(), media_type=encoder.get_content_type(),
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def run() -> None:
    uvicorn.run("studio.api.main:app", host="0.0.0.0", port=8080)
