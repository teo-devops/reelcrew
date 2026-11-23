"""MCP `capabilities`: operaciones de producción neutrales, ejecutadas como jobs durables.

Sustituye a llamar herramientas pesadas "en directo" desde el agente:
- La llamada MCP solo ENCOLA un job (CapabilityJobWorkflow) y espera un rato acotado.
- El job lo ejecuta un worker edge junto a la herramienta (GPU con ComfyUI, workstation con NLE).
- Si la conexión se corta, el job sigue; el agente lo recupera con `get_job`.

El agente nunca sabe si ComfyUI está en un pod, en una máquina dedicada o en la nube:
eso es config/capabilities.yaml.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from studio.integrations.templates import list_templates, template_family
from studio.models import CapabilityJob
from studio.orchestrator.client import Studio
from studio.platforms import capabilities, provider_available
from studio.voice import jobs as voice_jobs
from studio.voice.library import FUNCTIONS, list_voices, load_voice
from studio.voice.script import prepare

ROLE = os.environ.get("STUDIO_AGENT_ROLE", "human")
server = MCPServer("capabilities", instructions=(
    "Operaciones de producción como jobs durables: generar imagen/vídeo/voz, previsualizar o conformar "
    "un timeline OTIO, renderizar masters. Cada tool devuelve el resultado si termina dentro de "
    "wait_s; si no, devuelve un job id: consúltalo con get_job sin relanzarlo."))


async def _run(capability: str, params: dict[str, Any], branch: str, project: str = "",
               campaign_id: str = "", provider: str | None = None, wait_s: float = 120) -> dict:
    studio = await Studio.create()
    prefs: dict[str, str] = {}
    if campaign_id:   # preferencias de proveedor de la campaña (Brief.generation_providers)
        try:
            prefs = (await studio.status(campaign_id)).get("generation_providers") or {}
        except Exception:  # noqa: BLE001 - sin campaña consultable, se usan rol/plantilla/defecto
            prefs = {}
    job = CapabilityJob(capability=capability, provider=provider, params=params, branch=branch,
                        project=project, campaign_id=campaign_id, requested_by=ROLE, campaign_providers=prefs)
    wid = await studio.submit_job(job)
    return await studio.get_job(wid, wait_s)


@server.tool()
def list_capabilities() -> dict[str, Any]:
    """Capacidades, proveedor por defecto y proveedores configurados (con `paid` si facturan por uso)."""
    return {k: {"description": v["description"], "default_provider": v["default_provider"],
                "providers": {p: {"paid": bool(s.get("paid")), "templates": s.get("templates", "")}
                              for p, s in v["providers"].items() if provider_available(s)}}
            for k, v in capabilities().items()}


@server.tool()
def list_generation_templates() -> dict[str, Any]:
    """Plantillas aprobadas: familia (image/video), parámetros e implementaciones (comfyui, higgsfield)."""
    return list_templates()


@server.tool()
async def generate(template: str, params: dict[str, Any], project: str, asset_id: str, branch: str,
                   input_asset_path: str | None = None, campaign_id: str = "",
                   provider: str | None = None, wait_s: float = 120,
                   input_assets: dict[str, str] | None = None) -> dict:
    """Genera imagen, vídeo o voz con una plantilla aprobada. La familia de la plantilla decide la
    capacidad (gen.image / gen.video / gen.voice). Salidas en silver/{project}/{asset_id}/genai/{job}/.
    input_assets: {parámetro de tipo input de la plantilla: ruta lakeFS} (para la voz usa `voiceover`).

    provider: déjalo vacío salvo que el brief o la persona pidan uno (p.ej. "higgsfield"); entonces se
    usa la preferencia de la campaña, la del rol o la de la plantilla, y si no la GPU propia."""
    family = template_family(template)
    return await _run(f"gen.{family}", {"template": template, "params": params, "asset_id": asset_id,
                                        "input_asset_path": input_asset_path, "input_assets": input_assets or {}},
                      branch, project, campaign_id, provider, wait_s)


@server.tool()
def voice_library() -> dict[str, Any]:
    """Voces registradas (con consentimiento) que se pueden usar en locuciones."""
    out: dict[str, Any] = {}
    for vid in list_voices(_store()):
        try:
            v = load_voice(vid, _store())
            out[vid] = {"version": v.version, "display_name": v.display_name, "accent": v.accent,
                        "owner": v.owner, "lexicon_terms": sorted(v.lexicon)}
        except (PermissionError, KeyError, ValueError) as e:
            out[vid] = {"error": str(e)}
    return out


@server.tool()
def prepare_voiceover(script: str, voice_id: str = "", max_seconds: float = 30) -> dict[str, Any]:
    """Prepara un guion para locución SIN generar nada: números/siglas a palabras, léxico de la voz y
    bloques de <= max_seconds cortados en final de frase. Revisa el resultado antes de `voiceover`."""
    lexicon = load_voice(voice_id, _store()).lexicon if voice_id else {}
    blocks = prepare(script, lexicon, max_seconds)
    return {"blocks": [b.model_dump() for b in blocks],
            "total_est_seconds": round(sum(b.est_seconds for b in blocks), 1)}


@server.tool()
async def voiceover(text: str, voice_id: str, video_id: str, index: int, function: str, project: str,
                    asset_id: str, branch: str, source_audio_path: str | None = None, seed: int | None = None,
                    campaign_id: str = "", provider: str | None = None, wait_s: float = 180) -> dict:
    """Genera UN bloque de voz en off con una voz de la biblioteca (capacidad gen.voice).

    text: un bloque ya preparado con `prepare_voiceover` (<= 30 s).
    function: hook | desarrollo | cierre (decide el preset de expresividad).
    index: número del bloque en el vídeo (nombra el fichero <video_id>_clip_<NN>_<function>).
    source_audio_path: locución guía grabada (ruta lakeFS). Si se da, se conserva su interpretación y solo
      se cambia el timbre; `text` queda como referencia para el QA.
    La semilla por defecto es la misma para todos los bloques del vídeo: no la cambies salvo para regenerar."""
    if function not in FUNCTIONS:
        raise ValueError(f"function debe ser una de {list(FUNCTIONS)}")
    profile = load_voice(voice_id, _store())
    spec = (voice_jobs.convert_job(profile, source_audio_path, video_id=video_id, index=index, function=function)
            if source_audio_path else
            voice_jobs.tts_job(profile, text, video_id=video_id, index=index, function=function, seed=seed))
    res = await _run("gen.voice", {**spec, "asset_id": asset_id, "input_asset_path": None,
                                   "voice": {"voice_id": voice_id, "version": profile.version, "text": text}},
                     branch, project, campaign_id, provider, wait_s)
    return res


def _store():  # noqa: ANN202 - import diferido: el servidor arranca sin lakeFS para listar herramientas
    from studio.medallion.store import MediaStore
    return MediaStore()


@server.tool()
async def preview_timeline(otio_path: str, branch: str, platform: str, out_path: str,
                           wait_s: float = 300) -> dict:
    """Renderiza un borrador mp4 de un timeline OTIO a partir de proxies (sin NLE).
    out_path: ruta silver destino, p.ej. silver/{campaign}/{deliverable}/preview_v1.mp4"""
    return await _run("timeline.preview", {"otio_path": otio_path, "platform": platform, "out_path": out_path},
                      branch, wait_s=wait_s)


@server.tool()
async def conform_timeline(otio_path: str, branch: str, nle_project: str, timeline_name: str,
                           platform: str, provider: str | None = None, wait_s: float = 300) -> dict:
    """Materializa un timeline OTIO en la NLE de acabado (proyecto + timeline con media enlazada)."""
    return await _run("timeline.conform", {"otio_path": otio_path, "nle_project": nle_project,
                                           "timeline_name": timeline_name, "platform": platform},
                      branch, provider=provider, wait_s=wait_s)


@server.tool()
async def render_master(nle_project: str, timeline_name: str, platform: str, out_path: str, branch: str,
                        provider: str | None = None, wait_s: float = 600) -> dict:
    """Renderiza el master de una timeline con el preset de plataforma y lo sube a out_path (silver)."""
    return await _run("render.master", {"nle_project": nle_project, "timeline_name": timeline_name,
                                        "platform": platform, "out_path": out_path},
                      branch, provider=provider, wait_s=wait_s)


# ---------------------------------------------------------------- grafismo (gfx.overlay)
@server.tool()
def list_overlay_templates() -> dict[str, Any]:
    """Plantillas de grafismo aprobadas (workflows/reelkit, workflows/hyperframes): motor, descripción y
    parámetros. Rellena parámetros; no edites paneles desde un job."""
    from studio.gfx.templates import list_overlay_templates as _list
    return _list()


@server.tool()
def plan_overlay(template: str, params: dict[str, Any], transcript_path: str, base_path: str, branch: str,
                 out_path: str, duration_s: float | None = None) -> dict[str, Any]:
    """Crea el plan de un overlay (segmentos 1/3-3/3, cues por palabra, golpes de subtítulo) desde la
    transcripción de silver y lo guarda en out_path (silver/{campaign}/{deliverable}/gfx/plan_v{n}.json),
    con su .srt al lado. Determinista y rápido: no renderiza. Un cue sin palabra falla con el motivo.
    duration_s: duración de la base si la transcripción no la trae."""
    from studio.gfx.plan import make_plan, srt, summary
    from studio.medallion.layers import layer_of
    from studio.models import AssetRef

    store = _store()
    with tempfile.TemporaryDirectory() as tmp:
        tpath = store.get_file(AssetRef(layer=layer_of(transcript_path), path=transcript_path, branch=branch),
                               Path(tmp) / "transcript.json")
        transcript = json.loads(tpath.read_text(encoding="utf-8"))
    plan = make_plan(template, params, transcript, duration_s,
                     sources={"transcript": transcript_path, "base": base_path})
    store.put_json(plan, out_path, branch)
    srt_path = out_path.rsplit(".", 1)[0] + ".srt"
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "captions.srt"
        f.write_text(srt(plan), encoding="utf-8")
        store.put_file(f, srt_path, branch, "other")
    store.commit(branch, f"[{ROLE}] plan de grafismo {out_path}", {"template": template})
    return {**summary(plan), "plan_path": out_path, "srt_path": srt_path}


@server.tool()
async def overlay_stills(plan_path: str, base_path: str, times: list[float], branch: str, out_path: str,
                         wait_s: float = 180) -> dict:
    """Hoja de contacto: un fotograma por tiempo con el overlay compuesto sobre la base (PNG en out_path).
    Es lo que se revisa en el gate de storyboard: compruébala antes de render_overlay."""
    return await _run("gfx.overlay", {"mode": "stills", "plan_path": plan_path, "base_path": base_path,
                                      "times": times, "out_path": out_path}, branch, wait_s=wait_s)


@server.tool()
async def render_overlay(plan_path: str, branch: str, out_path: str, format: str = "mov",
                         provider: str | None = None, project: str = "", wait_s: float = 600) -> dict:
    """Renderiza el overlay con alfa (gfx.overlay): mov = QuickTime Animation (lo lee la NLE), webm = VP9.
    provider: vacío = reelkit (plan_path); "hyperframes" = proyecto HyperFrames en `project`."""
    params: dict[str, Any] = {"plan_path": plan_path, "out_path": out_path, "format": format}
    if provider == "hyperframes":
        params = {"project": project, "out_path": out_path, "format": format}
    return await _run("gfx.overlay", params, branch, provider=provider, wait_s=wait_s)


@server.tool()
async def render_master_overlay(base_path: str, overlays: list[dict[str, Any]], platform: str, out_path: str,
                                branch: str, wait_s: float = 900) -> dict:
    """Master de un entregable overlay_on_base (render.master, proveedor ffmpeg): base intacta + overlays
    [{path, start}] con alfa, una sola compresión, preset y loudness de la plataforma. Devuelve medidas."""
    return await _run("render.master", {"base_path": base_path, "overlays": overlays, "platform": platform,
                                        "out_path": out_path}, branch, provider="ffmpeg", wait_s=wait_s)


@server.tool()
async def get_job(job_id: str, wait_s: float = 60) -> dict:
    """Estado/resultado de un job lanzado antes. No relances el job: consulta aquí."""
    return await (await Studio.create()).get_job(job_id, wait_s)


def main() -> None:
    server.run(os.environ.get("MCP_TRANSPORT", "stdio"))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
