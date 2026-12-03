"""API HTTP (FastAPI): puerta para la web de revisión, integraciones y automatizaciones."""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from studio import telemetry
from studio.activity_feed import CHANNEL
from studio.agui import gates_event, state_snapshot, to_agui
from studio.api.deps import kind_of as _kind
from studio.api.deps import not_found as _not_found
from studio.api.deps import state, studio
from studio.api.deps import with_preview_urls as _with_preview_urls
from studio.config import get_settings
from studio.models import Brief
from studio.platforms import capabilities, platforms, provider_available, routing

log = logging.getLogger("studio.api")
SNAPSHOT_EVERY_S = 10
FULL_SNAPSHOT_EVERY_S = 60
SHUTDOWN_GRACE_S = 5   # segundos para cerrar conexiones abiertas (SSE) al parar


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


class Decision(BaseModel):
    approved: bool
    notes: str = ""
    by: str = ""
    action: str = ""        # gates de fallo: retry | skip | abort


class ControlRequest(BaseModel):
    reason: str = ""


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
            "kitsu": s.kitsu_public_url if s.kitsu_url else "",
            "api_docs": f"{s.api_public_url.rstrip('/')}/docs", "comfyui": s.comfyui_ui_url}


@app.get("/services")
async def services() -> dict:
    """Servicios de la plataforma (qué es cada uno, para qué, dónde abrirlo y qué comprobaciones de /ops/health
    dicen si funciona) y dónde vive el material. Fuente de la página Sistema → Servicios."""
    from studio.medallion.layers import Layer
    s = get_settings()
    lakefs_repo_ui = f"{s.lakefs_ui_url.rstrip('/')}/repositories/{s.lakefs_repo}"
    items = [
        {"id": "web", "name": "Web de producción", "url": s.web_origins.split(",")[0].strip(),
         "purpose": "Lanzar campañas, aprobar gates y ver resultados.", "checks": []},
        {"id": "api", "name": "API (documentación)", "url": f"{s.api_public_url.rstrip('/')}/docs",
         "purpose": "La API que usan la web, los MCP y los agentes. /docs es su referencia interactiva.",
         "checks": ["config.load"]},
        {"id": "temporal", "name": "Temporal", "url": s.temporal_ui_url,
         "purpose": "Orquestador: cada campaña, entregable y job es un workflow durable con su historial.",
         "checks": ["temporal.connect", "workers.studio-agents", "workers.studio-media"]},
        {"id": "lakefs", "name": "lakeFS (lago de media)", "url": lakefs_repo_ui,
         "purpose": "El material: capas bronze/silver/gold con historial tipo git y una rama por campaña.",
         "checks": ["storage.lakefs", "storage.lakefs_repo"]},
        {"id": "s3", "name": "Almacenamiento S3", "url": "",
         "purpose": f"Donde lakeFS guarda los ficheros (bucket {s.lakefs_bucket}). Sin interfaz propia: "
                    "se navega desde lakeFS.", "endpoint": s.s3_endpoint, "checks": ["storage.s3"]},
        {"id": "postgres", "name": "Postgres", "url": "",
         "purpose": "Catálogo de campañas y actividad en vivo de los agentes.", "checks": ["database.postgres"]},
        {"id": "comfyui", "name": "ComfyUI (GPU)", "url": s.comfyui_ui_url,
         "purpose": "Generación de imagen, vídeo y voz en la GPU propia.",
         "checks": ["workers.comfy-image", "workers.comfy-video", "workers.comfy-voice"]},
        {"id": "resolve", "name": "DaVinci Resolve", "url": "",
         "purpose": "Acabado en la NLE (opcional). Sin él, el acabado es ffmpeg en el clúster.",
         "checks": ["workers.resolve-edge"], "enabled": s.resolve_enabled or s.resolve_session_enabled,
         "session": s.resolve_session_enabled},
        {"id": "langfuse", "name": "Langfuse", "url": s.langfuse_url if telemetry.enabled(s) else "",
         "purpose": "Trazas de cada agente (prompts, herramientas, coste).", "checks": ["observability.otel"],
         "enabled": telemetry.enabled(s)},
        {"id": "kitsu", "name": "Kitsu", "url": s.kitsu_public_url if s.kitsu_url else "",
         "purpose": "Revisión de media con el equipo (si está configurado; si no, los gates se revisan en la web).",
         "checks": [], "enabled": bool(s.kitsu_url)},
    ]
    layers = [
        {"layer": Layer.BRONZE.value, "branch": s.lakefs_main_branch,
         "pattern": "bronze/{proyecto}/{aaaa-mm-dd}/{dispositivo}/{fichero}",
         "what": "El material original, tal como llega. Inmutable."},
        {"layer": Layer.SILVER.value, "branch": "campaign-<id>",
         "pattern": "silver/{campaña}/{video_id}/{entregable}/…",
         "what": "El trabajo de cada campaña: proxies, transcripciones, montajes, looks, mezclas y masters."},
        {"layer": Layer.GOLD.value, "branch": s.lakefs_main_branch,
         "pattern": "gold/{campaña}/{entregable}/v{n}/manifest.json",
         "what": "Lo aprobado (QA + revisión humana): el manifiesto apunta al master, subtítulos y copy."},
    ]
    for layer in layers:   # silver vive en cada rama de campaña; tras aprobar también llega a main
        layer["url"] = f"{lakefs_repo_ui}/objects?ref={s.lakefs_main_branch}&path={layer['layer']}%2F"
    return {"services": [i for i in items if i.get("enabled", True) or i["checks"]],
            "storage": {"repo": s.lakefs_repo, "bucket": s.lakefs_bucket, "lakefs_url": lakefs_repo_ui,
                        "main_branch": s.lakefs_main_branch, "campaign_branch": "campaign-<id>",
                        "persistent": s.storage_persistent, "data_dir": s.storage_data_dir, "layers": layers}}


@app.get("/platforms")
async def list_platforms() -> list[dict]:
    from studio.platforms import target_platforms
    return [{"id": k, "aspect": platforms()[k].get("aspect"), "resolution": platforms()[k].get("resolution"),
             "ideal_duration_s": platforms()[k].get("ideal_duration_s")} for k in target_platforms()]


LAYERS = ("bronze/", "silver/", "gold/")


@app.get("/assets")
async def list_assets(prefix: str = Query("bronze/", description="prefijo: bronze/, silver/ o gold/…"),
                      branch: str = Query("", description="rama de lakeFS (por defecto main)"),
                      limit: int = Query(200, le=1000),
                      previews: bool = Query(False, description="añade la URL firmada de cada fichero (miniaturas)"),
                      ) -> list[dict]:
    """Material del lago por capa. Bronze y gold se leen en main; silver, en la rama de la campaña. Con
    `previews`, solo vídeos e imágenes y cada fila lleva `url` (firmada, para la miniatura en el navegador)."""
    if not prefix.startswith(LAYERS) or ".." in prefix:
        raise HTTPException(400, "El prefijo debe empezar por bronze/, silver/ o gold/")
    if branch and not (branch == get_settings().lakefs_main_branch or branch.startswith("campaign-")):
        raise HTTPException(400, "Solo se pueden listar main o ramas de campaña (campaign-<id>)")
    from studio.medallion.store import MediaStore
    ref = branch or get_settings().lakefs_main_branch
    try:
        paths = await asyncio.to_thread(MediaStore().list, prefix, ref, limit)
    except Exception as e:  # noqa: BLE001 - lakeFS caído o rama inexistente
        raise HTTPException(503, f"No se pudo listar el lago ({ref}): {e}") from e
    # Sin los sidecars (.probe.json) ni las bibliotecas internas (_voices, _brand…) salvo que se pidan
    internal = prefix.split("/")[1:2] and prefix.split("/")[1].startswith("_")
    paths = [p for p in paths if not p.endswith(".probe.json")
             and (internal or not (p.count("/") >= 2 and p.split("/")[1].startswith("_")))]
    rows = [{"path": p, "kind": _kind(p), "layer": p.split("/", 1)[0], "branch": ref} for p in paths]
    if not previews:
        return rows
    rows = [r for r in rows if r["kind"] in ("video", "image")]
    return await asyncio.to_thread(_with_preview_urls, rows)




# ------------------------------------------------------------------ catálogo (solo lectura, desde config/)
@app.get("/capabilities")
async def list_caps() -> dict:
    """Capacidades con todos sus proveedores: dónde corren, si facturan y si están configurados aquí."""
    out: dict[str, Any] = {}
    for k, v in capabilities().items():
        out[k] = {"description": " ".join(str(v.get("description", "")).split()),
                  "default_provider": v.get("default_provider", ""), "overflow": v.get("overflow"),
                  "providers": {p: {"queue": spec.get("queue", ""), "activity": spec.get("activity", ""),
                                    "templates": spec.get("templates", ""), "paid": bool(spec.get("paid")),
                                    "requires": spec.get("requires", []), "available": provider_available(spec)}
                                for p, spec in v.get("providers", {}).items()}}
    return out


@app.get("/templates")
async def list_all_templates() -> dict:
    """Plantillas aprobadas: de generación (gen.image/video/voice) y de grafismo (gfx.overlay)."""
    from studio.gfx.templates import list_overlay_templates
    from studio.integrations.templates import list_templates
    return {"generation": list_templates(), "overlay": list_overlay_templates()}




def _frontmatter(text: str) -> dict[str, Any]:
    import yaml
    if not text.startswith("---"):
        return {}
    head = text.split("---", 2)[1]
    return yaml.safe_load(head) or {}


@app.get("/agents")
async def agents() -> list[dict]:
    """El equipo de agentes: rol (.claude/agents), dónde corre, modelo, MCP y skills."""
    roles = routing().get("roles", {})
    out = []
    for f in sorted((get_settings().repo_root / ".claude" / "agents").glob("*.md")):
        fm = _frontmatter(f.read_text(encoding="utf-8"))
        name = fm.get("name", f.stem)
        r = roles.get(name, {}) or {}
        split = lambda v: [x.strip() for x in v.split(",")] if isinstance(v, str) else list(v or [])  # noqa: E731
        out.append({"name": name, "description": fm.get("description", ""), "tools": split(fm.get("tools")),
                    "skills": split(fm.get("skills")), "queue": r.get("queue", ""), "model": r.get("model", ""),
                    "mcp": r.get("mcp", []), "providers": r.get("providers", {})})
    return out


@app.get("/voices")
async def voices() -> list[dict]:
    """Biblioteca de voces: idioma, acento y si tienen documento de consentimiento. Necesita lakeFS."""
    from studio.medallion.store import MediaStore
    from studio.voice.library import list_voices, load_voice

    def load() -> list[dict]:
        store = MediaStore()
        rows = []
        for vid in list_voices(store):
            try:
                v = load_voice(vid, store)
                rows.append({"id": vid, "version": v.version, "display_name": v.display_name, "accent": v.accent,
                             "language": v.language, "owner": v.owner, "lexicon_terms": len(v.lexicon),
                             "consent": bool(v.consent_file) and store.exists(v.consent_path(), "main"),
                             "error": ""})
            except (PermissionError, KeyError, ValueError) as e:
                rows.append({"id": vid, "version": 0, "display_name": vid, "accent": "", "language": "",
                             "owner": "", "lexicon_terms": 0, "consent": False, "error": str(e)})
        return rows
    try:
        return await asyncio.to_thread(load)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudo leer la biblioteca de voces: {e}") from e


# ------------------------------------------------------------------ jobs de capacidades
@app.get("/jobs")
async def jobs(limit: int = Query(50, le=200), campaign_id: str = "") -> list[dict]:
    try:
        return await studio().list_jobs(limit=limit, campaign_id=campaign_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudieron listar los jobs: {e}") from e


@app.get("/jobs/{job_id}")
async def job_detail(job_id: str) -> dict:
    try:
        res = await studio().get_job(job_id, 0)
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Job no encontrado: {job_id}") from e
        raise HTTPException(503, f"No se pudo consultar el job: {e}") from e
    return await asyncio.to_thread(_with_preview_urls, res)


# ------------------------------------------------------------------ operación (solo lectura)
@app.get("/ops/health")
async def ops_health(area: Annotated[list[str] | None, Query()] = None) -> dict:
    """Salud de la instalación (lo mismo que `studio-doctor` y la tool `doctor` del MCP studio-ops)."""
    from studio.ops.checks import run_checks
    return (await run_checks(set(area) if area else None)).model_dump()


@app.get("/ops/stuck")
async def ops_stuck(older_than_s: int = Query(900, ge=60)) -> list[dict]:
    from studio.ops.temporal import client_or_none, stuck
    client, err = await client_or_none()
    if client is None:
        raise HTTPException(503, f"Temporal no responde: {err}")
    return await stuck(client, older_than_s)


@app.get("/ops/workflows/{workflow_id}")
async def ops_explain(workflow_id: str) -> dict:
    from studio.ops.temporal import client_or_none, explain
    client, err = await client_or_none()
    if client is None:
        raise HTTPException(503, f"Temporal no responde: {err}")
    try:
        return await explain(client, workflow_id)
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Workflow no encontrado: {workflow_id}") from e
        raise HTTPException(503, f"No se pudo consultar el workflow: {e}") from e


# ------------------------------------------------------------------ campañas
@app.get("/campaigns")
async def list_campaigns(limit: int = Query(50, le=200)) -> list[dict]:
    return await studio().list_campaigns(limit=limit)


@app.post("/campaigns")
async def submit(brief: Brief) -> dict:
    for v in brief.effective_videos():
        from studio.platforms import target_platforms
        unknown = set(v.platforms) - set(target_platforms())
        if unknown:
            raise HTTPException(422, f"Vídeo '{v.title}': plataformas desconocidas {sorted(unknown)}")
    caps = capabilities()
    for cap, prov in brief.generation_providers.items():
        spec = caps.get(cap, {}).get("providers", {}).get(prov)
        if spec is None:
            raise HTTPException(422, f"generation_providers: '{prov}' no es un proveedor de '{cap}'")
        if not provider_available(spec):
            raise HTTPException(422, f"generation_providers: '{prov}' no está configurado en esta instalación")
    if brief.brand and brief.brand != "default":
        brief = brief.model_copy(update={"brand_version": await asyncio.to_thread(_pin_brand, brief)})
    return {"campaign_id": await studio().submit(brief)}


def _pin_brand(brief: Brief) -> int:
    """El kit existe y la campaña queda fijada a una versión (la última si no se pidió una)."""
    from studio.api.routers.brand import _store_or_none
    from studio.brand.library import list_kits, versions

    s = _store_or_none()
    if brief.brand not in list_kits(s):
        raise HTTPException(422, f"El brand kit '{brief.brand}' no existe (web → Marca)")
    vs = versions(s, brief.brand) if s is not None else []
    if brief.brand_version and brief.brand_version not in vs:
        raise HTTPException(422, f"El brand kit '{brief.brand}' no tiene la versión {brief.brand_version}")
    return brief.brand_version or (vs[-1] if vs else 0)




@app.get("/campaigns/{campaign_id}")
async def status(campaign_id: str) -> dict:
    try:
        return await studio().status(campaign_id)
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Campaña no encontrada: {campaign_id}") from e
        raise HTTPException(503, f"No se pudo consultar la campaña: {e}") from e


def _final_pieces(outputs: list[dict]) -> dict:
    """De todas las salidas de un entregable, las que se publican: el master (vídeo master_*), los subtítulos
    (.srt) y el copy (copy*.json). Si hay varias versiones, la más alta (v3 > v2 > v1)."""
    def last(pred: Any) -> dict | None:
        hits = [o for o in outputs if pred(o["path"].rsplit("/", 1)[-1].lower())]
        return sorted(hits, key=lambda o: o["path"])[-1] if hits else None
    return {"master": last(lambda n: n.startswith("master") and n.endswith((".mp4", ".mov"))),
            "captions": last(lambda n: n.endswith((".srt", ".vtt"))),
            "copy": last(lambda n: n.startswith("copy") and n.endswith(".json"))}


def _publish_package(s: Any, outputs: list[dict]) -> dict | None:
    """publish.json del entregable (fase 5) con cada variante como fichero del lago (para firmar su URL)."""
    from studio.models import AssetRef

    ref = next((o for o in reversed(outputs) if o["path"].endswith("publish/publish.json")), None)
    if not ref:
        return None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = json.loads(s.get_file(AssetRef.model_validate(ref), Path(tmp) / "p.json").read_text("utf-8"))
    except Exception:  # noqa: BLE001 - sin el paquete se muestran las piezas finales de siempre
        return None
    for v in pkg.get("variants", []):
        if v.get("path"):
            v["file"] = {"layer": v["path"].split("/", 1)[0], "path": v["path"], "branch": ref.get("branch", "main"),
                         "kind": "video"}
    return pkg


@app.get("/campaigns/{campaign_id}/results")
async def campaign_results(campaign_id: str) -> dict:
    """Entregables promovidos a gold: manifiesto (QA y salidas) y las piezas finales con URL para ver o descargar."""
    from studio.medallion.layers import Layer, slug

    def read() -> list[dict]:
        from studio.api.deps import store
        s = store()
        main = get_settings().lakefs_main_branch
        out = []
        for p in sorted(s.list(f"{Layer.GOLD}/{slug(campaign_id)}/", main, 500)):
            if not p.endswith("/manifest.json"):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                from studio.models import AssetRef
                f = s.get_file(AssetRef(layer=Layer.GOLD, path=p, branch=main), Path(tmp) / "m.json")
                m = json.loads(f.read_text(encoding="utf-8"))
            out.append({**m, "manifest_path": p, "final": _final_pieces(m.get("outputs", [])),
                        "publish": _publish_package(s, m.get("outputs", []))})
        return out

    try:
        items = await asyncio.to_thread(read)
    except Exception as e:  # noqa: BLE001 - lakeFS caído: la página sigue sin resultados
        raise HTTPException(503, f"No se pudieron leer los resultados aprobados de la campaña: {e}") from e
    return {"results": await asyncio.to_thread(_with_preview_urls, items)}


@app.get("/campaigns/{campaign_id}/gates")
async def gates(campaign_id: str, all: bool = False) -> dict:  # noqa: A002
    if not all:
        return {"pending": await studio().pending_gates(campaign_id)}
    return {"gates": [g.model_dump(mode="json") for g in await studio().gates(campaign_id)]}


# ------------------------------------------------------------------ gates
@app.get("/gates")
async def inbox(status: str = Query("pending", pattern="^(pending|all)$")) -> list[dict]:
    """Bandeja de aprobaciones de todas las campañas en marcha (sin payload: es una lista)."""
    rows = await studio().list_campaigns(limit=100, running_only=True)

    async def of(c: dict) -> list[dict]:
        try:
            gs = await studio().gates(c["campaign_id"])
        except Exception:  # noqa: BLE001 - una campaña sin worker no tumba la bandeja
            return []
        return [{**g.model_dump(mode="json", exclude={"payload"}), "campaign_title": c["title"]}
                for g in gs if status == "all" or g.status == "pending"]
    return [g for gs in await asyncio.gather(*(of(c) for c in rows)) for g in gs]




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
        await studio().decide(gate_id, d.approved, d.notes, d.by or x_studio_user or "human", d.action)
    except GateError as e:
        raise HTTPException(e.status, str(e)) from e
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Gate no encontrado: {gate_id}") from e
        raise HTTPException(503, f"No se pudo enviar la decisión: {e}") from e
    return {"ok": True}


@app.post("/campaigns/{campaign_id}/{action}")
async def control_campaign(campaign_id: str, action: str, body: ControlRequest,
                           x_studio_user: str | None = Header(default=None)) -> dict:
    """Pausar, reanudar o cancelar una campaña en marcha (se propaga a sus entregables)."""
    from studio.orchestrator.client import GateError

    if action not in ("pause", "resume", "cancel"):
        raise HTTPException(404, f"Acción desconocida: {action}")
    who = (x_studio_user or "").strip()
    if not who:
        raise HTTPException(401, "Falta tu nombre (cabecera x-studio-user): ponlo en la web antes de cambiar nada")
    try:
        return await studio().control(campaign_id, action, who, body.reason)
    except GateError as e:
        raise HTTPException(e.status, str(e)) from e
    except Exception as e:  # noqa: BLE001
        if _not_found(e):
            raise HTTPException(404, f"Campaña no encontrada: {campaign_id}") from e
        raise HTTPException(503, f"No se pudo enviar la orden: {e}") from e


@app.get("/agents/state")
async def agents_state(campaign_id: str = "") -> dict:
    """Qué hace ahora cada rol (su último evento en 24 h): punto de partida de la oficina de Agentes."""
    import psycopg

    from studio.activity_feed import ensure_schema, latest_by_role

    try:
        async with await psycopg.AsyncConnection.connect(get_settings().database_url, autocommit=True) as conn:
            await ensure_schema(conn)
            return {"roles": await latest_by_role(conn, campaign_id)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudo leer la actividad: {e}") from e


# ------------------------------------------------------------------ actividad en vivo (AG-UI / SSE)
async def _feed(campaign_id: str, after_id: int | None) -> AsyncIterator[dict | None]:
    """Eventos guardados del feed (de una campaña o de todas): primero lo que el cliente no vio
    (`after_id`, o los últimos si es la primera vez) y después en vivo. None cada SNAPSHOT_EVERY_S sin
    eventos (para refrescar estado). LISTEN antes de leer el histórico: no se pierde nada entre medias."""
    import psycopg

    from studio.activity_feed import ensure_schema, events_after, recent

    url = get_settings().database_url
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as listen, \
            await psycopg.AsyncConnection.connect(url, autocommit=True) as read:
        await ensure_schema(read)
        await listen.execute(f"LISTEN {CHANNEL}")
        backlog = await (events_after(read, after_id, campaign_id) if after_id is not None
                         else recent(read, campaign_id))
        last = after_id or 0
        for ev in backlog:
            last = ev["id"]
            yield ev
        while True:
            got = False
            async for n in listen.notifies(timeout=SNAPSHOT_EVERY_S):
                note = json.loads(n.payload)
                if campaign_id and note.get("campaign_id") != campaign_id:
                    continue
                if note.get("id", 0) <= last:
                    continue
                for ev in await events_after(read, last, campaign_id):
                    last = ev["id"]
                    got = True
                    yield ev
            if not got:
                yield None


def _resume_from(request: Request, since: int | None) -> int | None:
    """Desde dónde seguir: cabecera Last-Event-ID (reconexión del EventSource) o ?since=."""
    raw = request.headers.get("last-event-id")
    if raw and raw.isdigit():
        return int(raw)
    return since


def _sse(campaign_id: str, request: Request, since: int | None) -> StreamingResponse:
    from ag_ui.encoder import EventEncoder

    from studio.agui import state_delta, step_events, with_interrupts

    encoder = EventEncoder(accept=request.headers.get("accept"))
    base: dict = {}             # último estado enviado: los siguientes van como delta
    sent_gates: list[str] | None = None
    full_at = 0.0

    async def snapshot() -> AsyncIterator[str]:
        """Estado completo al conectar y cada FULL_SNAPSHOT_EVERY_S; entre medias, JSON Patch + pasos."""
        nonlocal base, full_at, sent_gates
        if not campaign_id:
            return
        st = await studio().status(campaign_id)
        pending = await studio().pending_gates(campaign_id, status=st)
        st = with_interrupts(st, pending)
        now = asyncio.get_running_loop().time()
        for e in step_events(base.get("stage"), st.get("stage", "")):
            yield encoder.encode(e)
        if not base or now - full_at >= FULL_SNAPSHOT_EVERY_S:
            yield encoder.encode(state_snapshot(st))
            full_at = now
        elif (delta := state_delta(base, st)) is not None:
            yield encoder.encode(delta)
        if pending != sent_gates:
            yield encoder.encode(gates_event(pending))
            sent_gates = pending
        base = st

    async def stream() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        try:
            async for chunk in snapshot():
                yield chunk
            last = loop.time()
            async for ev in _feed(campaign_id, _resume_from(request, since)):
                if await request.is_disconnected():
                    break
                events = to_agui(ev) if ev else []
                for i, e in enumerate(events):
                    # El id va en el último trozo: Last-Event-ID solo avanza con el evento completo
                    prefix = f"id: {ev['id']}\n" if ev and i == len(events) - 1 else ""
                    yield prefix + encoder.encode(e)
                if loop.time() - last >= SNAPSHOT_EVERY_S:
                    async for chunk in snapshot():
                        yield chunk
                    last = loop.time()
        except Exception as e:  # noqa: BLE001
            log.warning("stream de actividad %s cortado: %s", campaign_id or "global", e)

    return StreamingResponse(stream(), media_type=encoder.get_content_type(),
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/campaigns/{campaign_id}/activity")
async def activity(campaign_id: str, request: Request, since: int | None = None) -> StreamingResponse:
    """Stream SSE con eventos AG-UI: lo que hace cada agente + snapshots de estado de la campaña."""
    return _sse(campaign_id, request, since)


@app.get("/activity")
async def activity_all(request: Request, campaign_id: str = "", since: int | None = None) -> StreamingResponse:
    """Actividad de todos los agentes (o de una campaña), con replay: la usa la oficina de Agentes."""
    return _sse(campaign_id, request, since)


# ------------------------------------------------------------------ estudio de voz, marcas y playground
from studio.api.routers import register_routers  # noqa: E402 - después de crear la app

register_routers(app)


def run() -> None:
    # Sin límite, uvicorn espera a que se cierren los streams SSE de actividad abiertos por la web y
    # Kubernetes acaba matando el pod a los 30 s en cada despliegue. Con 5 s los cierra él; la web reconecta.
    uvicorn.run("studio.api.main:app", host="0.0.0.0", port=8080, timeout_graceful_shutdown=SHUTDOWN_GRACE_S)
