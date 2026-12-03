"""Playground: experimentar con las capacidades (imagen, vídeo, voz) sobre plantillas aprobadas, comparar
variantes, montar mockups con las safe zones de cada red y promover lo que valga a una campaña.

Todo ocurre en la rama `playground-<usuario>`. Los proveedores de pago solo se usan si la persona los elige
explícitamente y lo confirma (regla 9).
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from studio.api.deps import current_user, not_found, store, studio, with_preview_urls
from studio.jobs import submit_capability

router = APIRouter(tags=["playground"])
User = Annotated[str, Depends(current_user)]


def _http(e: Exception) -> HTTPException:
    if isinstance(e, HTTPException):
        return e
    if isinstance(e, KeyError):
        return HTTPException(404, str(e).strip("'\""))
    if isinstance(e, PermissionError):
        return HTTPException(403, str(e))
    if isinstance(e, ValueError):
        return HTTPException(422, str(e))
    return HTTPException(503, f"No se pudo acceder al playground: {e}")


async def _run(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args, **kw)
    except Exception as e:  # noqa: BLE001
        raise _http(e) from e


# ------------------------------------------------------------------ mockups: specs de plataforma
@router.get("/platforms/{platform}/mockup")
async def platform_mockup(platform: str) -> dict:
    """Marco de una red: resolución y zonas que tapa su interfaz (de config/platforms.yaml, fuente única)."""
    from studio.platforms import platform_spec, safe_zone_px

    try:
        spec = platform_spec(platform)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    w, h = spec.get("resolution", [1080, 1920])
    sz = safe_zone_px(spec)   # safe_zone va en la referencia 1080: a píxeles de esta resolución
    zones = [z for z in (
        {"id": "top", "label": "Cabecera de la app", "x": 0, "y": 0, "w": w, "h": sz.get("top_px", 0)},
        {"id": "bottom", "label": "Texto, música y CTA", "x": 0, "y": h - sz.get("bottom_px", 0), "w": w,
         "h": sz.get("bottom_px", 0)},
        {"id": "right", "label": "Botones de interacción", "x": w - sz.get("right_px", 0), "y": sz.get("top_px", 0),
         "w": sz.get("right_px", 0), "h": h - sz.get("top_px", 0) - sz.get("bottom_px", 0)},
    ) if z["w"] > 0 and z["h"] > 0]
    return {"platform": platform, "aspect": spec.get("aspect", ""), "width": w, "height": h, "zones": zones,
            "ideal_duration_s": spec.get("ideal_duration_s"), "max_duration_s": spec.get("max_duration_s")}


@router.get("/templates/{name}/schema")
async def template_schema(name: str) -> dict:
    """Parámetros de una plantilla de generación aprobada (para generar su formulario)."""
    from studio.integrations.templates import list_templates

    t = list_templates().get(name)
    if t is None:
        raise HTTPException(404, f"Plantilla desconocida: {name}")
    return {"name": name, **t}


# ------------------------------------------------------------------ sesiones
class NewSession(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@router.get("/playground/sessions")
async def list_sessions(user: User) -> list[dict]:
    from studio.playground import sessions
    from studio.playground.branch import playground_branch

    def load() -> list[dict]:
        s = store()
        return [{"sid": x.sid, "title": x.title, "owner": x.owner, "created": x.created, "runs": len(x.runs),
                 "mockups": len(x.mockups), "archived": x.archived}
                for x in sessions.list_sessions(s, playground_branch(user))]
    return await _run(load)


@router.post("/playground/sessions")
async def create_session(body: NewSession, user: User) -> dict:
    from studio.playground import sessions
    from studio.playground.branch import ensure_playground

    def create() -> dict:
        s = store()
        branch = ensure_playground(s, user)
        sess = sessions.Session(sid=sessions.new_id("s"), title=body.title.strip(), owner=user)
        sessions.save(s, branch, sess, f"[{user}] playground: sesión {sess.title}")
        return {"sid": sess.sid, "branch": branch}
    return await _run(create)


async def _job_view(wid: str) -> dict:
    try:
        return await studio().get_job(wid, 0)
    except Exception as e:  # noqa: BLE001
        return {"job": wid, "status": "UNKNOWN", "error": "no encontrado" if not_found(e) else str(e)}


@router.get("/playground/sessions/{sid}")
async def session_detail(sid: str, user: User) -> dict:
    """La sesión con el estado de cada job de sus runs y URLs para ver/escuchar las salidas."""
    from studio.playground import sessions
    from studio.playground.branch import playground_branch

    branch = playground_branch(user)
    sess = await _run(sessions.load, store(), branch, sid)
    wids = [w for r in sess.runs for w in r.jobs] + [m.job for m in sess.mockups if m.job]
    views = dict(zip(wids, await asyncio.gather(*(_job_view(w) for w in wids)), strict=True))
    data = sess.model_dump(mode="json")
    for r in data["runs"]:
        r["job_views"] = [views[w] for w in r["jobs"]]
    for m in data["mockups"]:
        m["job_view"] = views.get(m["job"]) if m["job"] else None
    data["branch"] = branch
    return await asyncio.to_thread(with_preview_urls, data)


class SessionPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    archived: bool | None = None


@router.patch("/playground/sessions/{sid}")
async def patch_session(sid: str, body: SessionPatch, user: User) -> dict:
    from studio.playground import sessions
    from studio.playground.branch import playground_branch

    def patch() -> dict:
        s, branch = store(), playground_branch(user)
        sess = sessions.load(s, branch, sid)
        if body.title is not None:
            sess.title = body.title.strip()
        if body.archived is not None:
            sess.archived = body.archived
        sessions.save(s, branch, sess, f"[{user}] playground: sesión {sid} actualizada")
        return {"ok": True}
    return await _run(patch)


# ------------------------------------------------------------------ runs
class RunRequest(BaseModel):
    kind: str = "template"                         # template | voice
    template: str = ""                             # plantilla aprobada (gen.image / gen.video)
    params: dict[str, Any] = Field(default_factory=dict)
    input_assets: dict[str, str] = Field(default_factory=dict)   # parámetro input -> ruta del lago
    seeds: list[int] = Field(default_factory=lambda: [42])
    provider: str | None = None
    confirm_paid: bool = False
    brand: str = ""                                # "<id>" o "<id>@<versión>": aplica su estilo de generación
    voice_id: str = ""                             # kind=voice
    function: str = "desarrollo"
    note: str = ""


def _brand_prompt(params: dict[str, Any], brand_ref: str, template: dict[str, Any]) -> tuple[dict[str, Any], str]:
    from studio.brand.library import load_kit
    from studio.gfx.brand import parse_ref

    kit_id, version = parse_ref(brand_ref)
    kit = load_kit(kit_id, version or None, store())
    gen = kit.generation or {}
    out = dict(params)
    if "prompt" in template["params"] and gen.get("prompt_prefix") and out.get("prompt"):
        out["prompt"] = f"{gen['prompt_prefix'].strip()}, {out['prompt']}"
    neg_key = next((k for k in ("negative", "negative_prompt") if k in template["params"]), None)
    if neg_key and gen.get("negative_prompt"):
        out[neg_key] = ", ".join(x for x in (out.get(neg_key, ""), gen["negative_prompt"]) if x)
    return out, f"{kit.id}@{kit.version}"


@router.post("/playground/sessions/{sid}/runs")
async def start_run(sid: str, body: RunRequest, user: User) -> dict:
    """Lanza un run: una variante (job) por semilla, todas en tu rama de playground."""
    from studio.integrations.templates import list_templates
    from studio.platforms import capabilities, provider_available
    from studio.playground import sessions
    from studio.playground.branch import ensure_playground

    seeds = list(dict.fromkeys(int(s) for s in body.seeds)) or [42]
    if len(seeds) > sessions.MAX_VARIANTS:
        raise HTTPException(422, f"Máximo {sessions.MAX_VARIANTS} variantes por run")
    run_id = sessions.new_id("r")

    if body.kind == "template":
        tpl = list_templates().get(body.template)
        if tpl is None:
            raise HTTPException(422, f"Plantilla no aprobada: '{body.template}'")
        capability = f"gen.{tpl['family']}"
        if tpl["family"] == "voice":
            raise HTTPException(422, "Para voz usa kind=voice con una voz de la biblioteca")
        unknown = set(body.params) - set(tpl["params"])
        if unknown:
            raise HTTPException(422, f"Parámetros que la plantilla no expone: {sorted(unknown)}")
        missing = [k for k, v in tpl["params"].items() if v.get("required") and v.get("type") != "input"
                   and k not in body.params]
        if missing:
            raise HTTPException(422, f"Faltan parámetros obligatorios: {missing}")
    elif body.kind == "voice":
        capability = "gen.voice"
        if not body.voice_id or not str(body.params.get("text", "")).strip():
            raise HTTPException(422, "Elige una voz y escribe el texto")
    else:
        raise HTTPException(422, "kind debe ser template o voice")

    if body.provider:
        spec = capabilities().get(capability, {}).get("providers", {}).get(body.provider)
        if spec is None or not provider_available(spec):
            raise HTTPException(422, f"Proveedor '{body.provider}' no disponible para {capability}")
        if spec.get("paid") and not body.confirm_paid:
            raise HTTPException(422, f"'{body.provider}' factura por uso: confirma el gasto para usarlo")

    def prepare() -> tuple[str, list[dict[str, Any]], str, sessions.Session]:
        s = store()
        branch = ensure_playground(s, user)
        sess = sessions.load(s, branch, sid)
        brand_pin = ""
        specs: list[dict[str, Any]] = []
        if body.kind == "template":
            params = dict(body.params)
            if body.brand:
                params, brand_pin = _brand_prompt(params, body.brand, tpl)
            for seed in seeds:
                p = {**params, **({"seed": seed} if "seed" in tpl["params"] else {})}
                specs.append({"template": body.template, "params": p, "asset_id": f"{sid}/{run_id}",
                              "input_asset_path": None, "input_assets": body.input_assets})
        else:
            from studio.voice.jobs import tts_job
            from studio.voice.library import load_voice
            from studio.voice.script import normalize

            profile = load_voice(body.voice_id, s)
            text = normalize(str(body.params["text"]), profile.lexicon, profile.language)
            for i, seed in enumerate(seeds, 1):
                spec = tts_job(profile, text, video_id=run_id, index=i, function=body.function, seed=seed,
                               filename_prefix=f"{run_id}_v{i:02d}")
                specs.append({**spec, "asset_id": f"{sid}/{run_id}", "input_asset_path": None,
                              "voice": {"voice_id": body.voice_id, "version": profile.version,
                                        "text": body.params["text"]}})
        return branch, specs, brand_pin, sess

    branch, specs, brand_pin, sess = await _run(prepare)
    jobs = [await submit_capability(studio(), capability, spec, branch=branch, project="_playground",
                                    provider=body.provider, requested_by=user) for spec in specs]
    run = sessions.Run(run_id=run_id, kind=body.kind, capability=capability, template=body.template,
                       params=body.params | ({"voice_id": body.voice_id, "function": body.function}
                                             if body.kind == "voice" else {}),
                       seeds=seeds, provider=body.provider or "", brand=brand_pin, jobs=jobs, by=user, note=body.note)

    def record() -> None:
        s = store()
        fresh = sessions.load(s, branch, sid)
        fresh.runs.append(run)
        sessions.save(s, branch, fresh, f"[{user}] playground: run {run_id} ({capability}, {len(jobs)} variantes)")
    await _run(record)
    return {"run_id": run_id, "jobs": jobs, "branch": branch, "brand": brand_pin, "title": sess.title}


# ------------------------------------------------------------------ mockups exportados
class MockupRequest(BaseModel):
    platform: str
    base_path: str
    overlay_path: str = ""
    overlay_start: float = 0.0


@router.post("/playground/sessions/{sid}/mockups")
async def export_mockup(sid: str, body: MockupRequest, user: User) -> dict:
    """Composición real (render.master con ffmpeg): base intacta + overlay con alfa, preset de la red."""
    from studio.platforms import platform_spec
    from studio.playground import sessions
    from studio.playground.branch import ensure_playground

    try:
        platform_spec(body.platform)
    except KeyError as e:
        raise HTTPException(422, str(e).strip("'\"")) from e
    mid = sessions.new_id("m")
    out = f"{sessions.ROOT}/{sid}/mockups/{mid}_{body.platform}.mp4"
    def branch_of_session() -> str:
        s = store()
        branch = ensure_playground(s, user)
        sessions.load(s, branch, sid)          # la sesión existe
        return branch
    branch = await _run(branch_of_session)
    overlays = [{"path": body.overlay_path, "start": body.overlay_start}] if body.overlay_path else []
    job = await submit_capability(studio(), "render.master",
                                  {"base_path": body.base_path, "overlays": overlays, "platform": body.platform,
                                   "out_path": out}, branch=branch, project="_playground", provider="ffmpeg",
                                  requested_by=user)

    def record() -> None:
        s = store()
        sess = sessions.load(s, branch, sid)
        sess.mockups.append(sessions.Mockup(mockup_id=mid, platform=body.platform, base_path=body.base_path,
                                            overlay_path=body.overlay_path, job=job, out_path=out))
        sessions.save(s, branch, sess, f"[{user}] playground: mockup {body.platform}")
    await _run(record)
    return {"mockup_id": mid, "job": job, "out_path": out}


# ------------------------------------------------------------------ promover a campaña
class PromoteRequest(BaseModel):
    campaign_id: str
    video_id: str
    paths: list[str]


@router.post("/playground/sessions/{sid}/runs/{run_id}/promote")
async def promote_run(sid: str, run_id: str, body: PromoteRequest, user: User) -> dict:
    """Copia las salidas elegidas a silver de la campaña (su rama), con la procedencia. Nunca main ni bronze."""
    from studio.playground import sessions
    from studio.playground.branch import playground_branch
    from studio.playground.promote import promote

    try:
        st = await studio().status(body.campaign_id)
    except Exception as e:  # noqa: BLE001
        if not_found(e):
            raise HTTPException(404, f"Campaña no encontrada: {body.campaign_id}") from e
        raise HTTPException(503, f"No se pudo consultar la campaña: {e}") from e
    video_ids = {str(v.get("id")) for v in st.get("videos", [])}
    if video_ids and body.video_id not in video_ids:
        raise HTTPException(422, f"La campaña no tiene el vídeo '{body.video_id}' ({sorted(video_ids)})")
    branch = playground_branch(user)

    def do() -> dict:
        s = store()
        sess = sessions.load(s, branch, sid)
        run = next((r for r in sess.runs if r.run_id == run_id), None)
        if run is None:
            raise KeyError(f"Run no encontrado: {run_id}")
        prefix = f"{sessions.ROOT}/{sid}/"
        if any(not p.startswith(prefix) for p in body.paths):
            raise ValueError("Solo se promueven salidas de esta sesión")
        refs = promote(s, source_branch=branch, paths=body.paths, campaign_id=body.campaign_id,
                       video_id=body.video_id, run_id=run_id, by=user,
                       provenance={"session": sid, "capability": run.capability, "template": run.template,
                                   "seeds": run.seeds, "brand": run.brand})
        run.promoted.append({"campaign_id": body.campaign_id, "video_id": body.video_id,
                             "paths": [r.path for r in refs], "by": user, "at": sessions.now()})
        sessions.save(s, branch, sess, f"[{user}] playground: run {run_id} promovido a {body.campaign_id}")
        return {"promoted": [r.model_dump(mode="json") for r in refs]}
    return await _run(do)
