"""Adaptador DaVinci Resolve (determinista, SIN LLM) para timeline.conform y render.master.

Usa directamente la API de scripting de Resolve (DaVinciResolveScript): para operaciones de
pipeline no hace falta que un agente "conduzca" el MCP paso a paso. El MCP nativo de Resolve
queda para el trabajo creativo fino de los agentes de acabado.

Requisitos: Resolve Studio abierto en esta workstation, scripting externo en "Local".
"""

from __future__ import annotations

import os
import platform
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from temporalio import activity

from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult
from studio.platforms import platform_spec
from studio.timeline.otio_tools import dumps, loads, media_paths, relink, summarize

_DEFAULT_MODULES = {
    "Darwin": "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules",
    "Windows": os.path.expandvars(
        r"%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting\Modules"),
    "Linux": "/opt/resolve/Developer/Scripting/Modules",
}


def _resolve() -> Any:
    mod = os.environ.get("RESOLVE_SCRIPT_API_MODULES") or _DEFAULT_MODULES.get(platform.system(), "")
    if mod and mod not in sys.path:
        sys.path.append(mod)
    import DaVinciResolveScript as dvr  # type: ignore[import-not-found]

    r = dvr.scriptapp("Resolve")
    if r is None:
        raise RuntimeError("No se puede conectar con Resolve: ¿está abierto y con scripting externo en Local?")
    return r


def _cache_dir(branch: str) -> Path:
    base = Path(os.environ.get("STUDIO_MEDIA_CACHE", Path.home() / "StudioMediaCache"))
    d = base / branch
    d.mkdir(parents=True, exist_ok=True)
    return d


def _project(pm: Any, name: str) -> Any:
    proj = pm.LoadProject(name)
    if proj is None:
        proj = pm.CreateProject(name)
    if proj is None:
        raise RuntimeError(f"No se pudo abrir/crear el proyecto '{name}'")
    return proj


def _timeline_by_name(project: Any, name: str) -> Any:
    for i in range(1, project.GetTimelineCount() + 1):
        tl = project.GetTimelineByIndex(i)
        if tl and tl.GetName() == name:
            return tl
    return None


@activity.defn
def conform_otio_resolve(job: CapabilityJob) -> CapabilityResult:
    p = job.params
    spec = platform_spec(p["platform"])
    w, h = spec["resolution"]
    fps = 30 if 30 in spec["fps"] else spec["fps"][0]
    use_originals = p.get("use_originals", True)
    store, cache = MediaStore(), _cache_dir(job.branch)

    def resolver(path: str) -> Path:
        dst = cache / path
        if not dst.exists():
            activity.heartbeat(path)
            store.get_file(AssetRef(layer=layer_of(path), path=path, branch=job.branch), dst)
        return dst

    tl = loads(resolver(p["otio_path"]).read_text(encoding="utf-8"))
    paths = media_paths(tl, prefer_source=use_originals)
    local_files = [str(resolver(x)) for x in paths]
    local_otio = cache / "timelines" / f"{p['timeline_name']}.otio"
    local_otio.parent.mkdir(parents=True, exist_ok=True)
    local_otio.write_text(dumps(relink(tl, resolver, prefer_source=use_originals)), encoding="utf-8")

    resolve = _resolve()
    pm = resolve.GetProjectManager()
    project = _project(pm, p["nle_project"])
    # Formato de timeline ANTES de importar (vertical nativo, no reencuadre al final)
    project.SetSetting("timelineResolutionWidth", str(w))
    project.SetSetting("timelineResolutionHeight", str(h))
    project.SetSetting("timelineFrameRate", str(fps))
    mp = project.GetMediaPool()
    mp.ImportMedia(local_files)
    if _timeline_by_name(project, p["timeline_name"]):
        raise ValueError(f"Ya existe la timeline '{p['timeline_name']}': usa un nombre versionado (_v2)")
    timeline = mp.ImportTimelineFromFile(str(local_otio), {"timelineName": p["timeline_name"],
                                                           "importSourceClips": False})
    if timeline is None:
        raise RuntimeError("Resolve rechazó el OTIO (revisa rutas de media y frame rate)")
    pm.SaveProject()
    return CapabilityResult(job_id=job.id, capability=job.capability, provider="resolve", ok=True,
                            detail={"nle_project": p["nle_project"], "timeline": timeline.GetName(),
                                    "media_linked": len(local_files), "otio": summarize(tl)})


@activity.defn
def render_resolve(job: CapabilityJob) -> CapabilityResult:
    p = job.params
    resolve = _resolve()
    pm = resolve.GetProjectManager()
    project = _project(pm, p["nle_project"])
    tl = _timeline_by_name(project, p["timeline_name"])
    if tl is None:
        raise ValueError(f"Timeline '{p['timeline_name']}' no encontrada en '{p['nle_project']}'")
    project.SetCurrentTimeline(tl)
    preset = p.get("preset", f"SOCIAL_{p['platform']}")
    if not project.LoadRenderPreset(preset):
        raise ValueError(f"Preset de render '{preset}' no existe en esta workstation (ver skill tool-davinci-resolve)")

    with tempfile.TemporaryDirectory() as tmp:
        name = Path(p["out_path"]).stem
        project.SetRenderSettings({"SelectAllFrames": True, "TargetDir": tmp, "CustomName": name})
        job_id = project.AddRenderJob()
        if not job_id:
            raise RuntimeError("No se pudo añadir el job de render")
        try:
            project.StartRendering([job_id], isInteractiveMode=False)
            while project.IsRenderingInProgress():
                activity.heartbeat(project.GetRenderJobStatus(job_id))
                time.sleep(5)
            status = project.GetRenderJobStatus(job_id)
            if status.get("JobStatus") != "Complete":
                raise RuntimeError(f"Render fallido: {status}")
        finally:
            project.DeleteRenderJob(job_id)
        files = sorted(Path(tmp).glob(f"{name}*"))
        if not files:
            raise RuntimeError("Render terminado pero sin fichero de salida")
        ref = MediaStore().put_file(files[0], p["out_path"], job.branch, "video",
                                    {"nle_project": p["nle_project"], "timeline": p["timeline_name"],
                                     "preset": preset})
        MediaStore().commit(job.branch, f"[{job.requested_by}] render {p['out_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider="resolve", ok=True,
                            outputs=[ref], detail={"render_status": status})
