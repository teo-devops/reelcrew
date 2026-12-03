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
from pathlib import Path, PurePosixPath
from typing import Any

from temporalio import activity

from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import (
    AssetRef,
    CapabilityJob,
    CapabilityResult,
    ResolveSession,
    ResolveSessionInput,
    Role,
    TaskResult,
    TaskStatus,
)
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


def project_name(campaign_id: str, deliverable_id: str) -> str:
    """Un proyecto por entregable: la cadencia y la resolución de un proyecto se fijan al importar."""
    return f"{campaign_id}__{deliverable_id}"


def _build_timeline(store: MediaStore, branch: str, otio_path: str, nle_project: str, timeline_name: str,
                    platform: str, *, use_originals: bool = True,
                    size: tuple[int, int] | None = None) -> tuple[Any, Any, Any, dict, tuple[int, int, float]]:
    """OTIO del lago -> timeline en Resolve (originales de bronze, vertical nativo, fps del montaje)."""
    from studio.timeline.ffmpeg_conform import timeline_fps

    spec = platform_spec(platform)
    cache = _cache_dir(branch)

    def resolver(path: str) -> Path:
        dst = cache / path
        if not dst.exists():
            activity.heartbeat(path)
            store.get_file(AssetRef(layer=layer_of(path), path=path, branch=branch), dst)
        return dst

    tl = loads(resolver(otio_path).read_text(encoding="utf-8"))
    w, h = size or tuple(spec["resolution"])
    fps = timeline_fps(tl, list(spec["fps"]))       # antes fijo a 30: los cortes caían fuera de fotograma
    local_files = [str(resolver(x)) for x in media_paths(tl, prefer_source=use_originals)]
    local_otio = cache / "timelines" / f"{timeline_name}.otio"
    local_otio.parent.mkdir(parents=True, exist_ok=True)
    local_otio.write_text(dumps(relink(tl, resolver, prefer_source=use_originals)), encoding="utf-8")

    resolve = _resolve()
    pm = resolve.GetProjectManager()
    project = _project(pm, nle_project)
    # Formato de timeline ANTES de importar (vertical nativo, no reencuadre al final)
    project.SetSetting("timelineResolutionWidth", str(w))
    project.SetSetting("timelineResolutionHeight", str(h))
    project.SetSetting("timelineFrameRate", f"{fps:g}")
    mp = project.GetMediaPool()
    mp.ImportMedia(local_files)
    if _timeline_by_name(project, timeline_name):
        raise ValueError(f"Ya existe la timeline '{timeline_name}': usa un nombre versionado (_v2)")
    timeline = mp.ImportTimelineFromFile(str(local_otio), {"timelineName": timeline_name,
                                                           "importSourceClips": False})
    if timeline is None:
        raise RuntimeError("Resolve rechazó el OTIO (revisa rutas de media y frame rate)")
    return resolve, project, timeline, summarize(tl), (int(w), int(h), float(fps))


@activity.defn
def conform_otio_resolve(job: CapabilityJob) -> CapabilityResult:
    p = job.params
    store = MediaStore()
    _, project, timeline, summary, (w, h, fps) = _build_timeline(
        store, job.branch, p["otio_path"], p.get("nle_project") or project_name(job.campaign_id, p["timeline_name"]),
        p["timeline_name"], p["platform"], use_originals=p.get("use_originals", True))
    _resolve().GetProjectManager().SaveProject()
    return CapabilityResult(job_id=job.id, capability=job.capability, provider="resolve", ok=True,
                            detail={"nle_project": project.GetName(), "timeline": timeline.GetName(),
                                    "fps": fps, "size": [w, h], "otio": summary})


# ---------------------------------------------------------------- sesión interactiva (ADR-0010)
def look_to_cdl(look: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[str]]:
    """El look del colorist (gfx.composite.look_filter) como CDL de Resolve. Es una APROXIMACIÓN: la CDL es
    slope/offset/power por canal + saturación; `selective` no tiene equivalente y queda anotado.
      eq.contrast c (pivote 0.5) -> slope c, offset 0.5(1-c) · eq.brightness b -> offset +b
      eq.gamma g -> power 1/g · eq.saturation s -> Saturation s
      balance r/g/b h(altas) -> slope 1+h/2 · m(medios) -> power 1-m/2 · s(sombras) -> offset +s/10"""
    if not look:
        return None, []
    notes: list[str] = []
    eq = look.get("eq") or {}
    c, b = float(eq.get("contrast", 1)), float(eq.get("brightness", 0))
    g = max(float(eq.get("gamma", 1)), 0.1)
    slope, offset, power = [c] * 3, [0.5 * (1 - c) + b] * 3, [1 / g] * 3
    bal = look.get("balance") or {}
    for i, ch in enumerate("rgb"):
        slope[i] *= 1 + float(bal.get(f"{ch}h", 0)) / 2
        power[i] *= 1 - float(bal.get(f"{ch}m", 0)) / 2
        offset[i] += float(bal.get(f"{ch}s", 0)) / 10
    if look.get("selective"):
        notes.append("El ajuste selectivo por color (`selective`) no tiene CDL: rehazlo en la sesión con un "
                     "cualificador HSL.")
    cdl: dict[str, Any] = {"NodeIndex": 1, "Slope": " ".join(f"{v:.4f}" for v in slope),
                           "Offset": " ".join(f"{v:.4f}" for v in offset),
                           "Power": " ".join(f"{v:.4f}" for v in power),
                           "Saturation": float(eq.get("saturation", 1))}
    return cdl, notes


INTERMEDIATE_CODECS = ("DNxHR HQX", "Apple ProRes 422 HQ", "DNxHR HQ", "Apple ProRes 422")


def pick_codec(codecs: dict[str, str], prefs: tuple[str, ...] = INTERMEDIATE_CODECS) -> str:
    """Elige el intermedio entre los códecs que esta instalación ofrece (GetRenderCodecs: descripción -> nombre).
    Los nombres cambian entre versiones y sistemas: se busca por descripción y se valida, nunca se supone."""
    for want in prefs:
        for desc, name in codecs.items():
            if want.lower() in desc.lower():
                return name
    raise RuntimeError(f"Ninguno de {list(prefs)} está entre los códecs de esta instalación: {sorted(codecs)}")


def session_size(spec: dict[str, Any], widths: list[int]) -> tuple[int, int]:
    """Timeline a 2160x3840 si todo el material llega a 2160 de ancho (el archivo y el reencuadre lo
    aprovechan); si no, a la resolución de entrega."""
    w, h = spec["resolution"]
    if spec.get("aspect") == "9:16" and widths and min(widths) >= 2160:
        return 2160, 3840
    return int(w), int(h)


def _deliverable_outputs(i: ResolveSessionInput) -> list[AssetRef]:
    return [o for r in i.results for o in r.outputs]


@activity.defn
def prepare_resolve_session(i: ResolveSessionInput) -> ResolveSession:
    """Prepara la sesión en la estación: proyecto `{campaña}__{entregable}`, timeline desde el OTIO con los
    originales, el look del colorist como CDL/LUT en el nodo 1 y la página Color abierta. Devuelve con qué
    se rehará el master (overlays de la receta del master ffmpeg)."""
    import json
    import subprocess

    from studio.publish import recipe_path

    d, store = i.deliverable, MediaStore()
    outs = _deliverable_outputs(i)
    otio = next((o for o in reversed(outs) if o.path.endswith(".otio")), None)
    if otio is None:
        raise ValueError("El entregable no tiene timeline OTIO: no hay montaje que abrir en Resolve")
    master = next((o for o in reversed(outs) if PurePosixPath(o.path).name.startswith("master")
                   and o.path.endswith(".mp4")), None)
    cache = _cache_dir(i.branch)
    recipe: dict[str, Any] = {}
    if master and store.exists(recipe_path(master.path), i.branch):
        rp = recipe_path(master.path)
        recipe = json.loads(store.get_file(AssetRef(layer=layer_of(rp), path=rp, branch=i.branch),
                                           cache / rp).read_text("utf-8"))
    # tamaño de la timeline según el material original
    from studio.timeline.otio_tools import loads as _loads
    tl_local = store.get_file(AssetRef(layer=layer_of(otio.path), path=otio.path, branch=i.branch), cache / otio.path)
    widths = []
    for path in media_paths(_loads(tl_local.read_text("utf-8")), prefer_source=True):
        f = store.get_file(AssetRef(layer=layer_of(path), path=path, branch=i.branch), cache / path) \
            if not (cache / path).exists() else cache / path
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width",
                              "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip()
        if out.isdigit():
            widths.append(int(out))
    spec = platform_spec(d.platform)
    size = session_size(spec, widths)
    name = project_name(i.campaign_id, d.id)
    tl_name = f"{d.id}_sesion_r{i.revision}"
    resolve, project, timeline, _, (w, h, fps) = _build_timeline(store, i.branch, otio.path, name, tl_name,
                                                                 d.platform, size=size)
    project.SetSetting("colorScienceMode", "davinciYRGBColorManagedv2")
    cdl, notes = look_to_cdl(recipe.get("look"))
    lut = (recipe.get("look") or {}).get("lut")
    lut_local = ""
    if lut:
        from studio.edge.inputs import fetch_input
        lut_local = str(fetch_input(store, lut, i.branch, cache / "in" / lut))
    for item in timeline.GetItemListInTrack("video", 1) or []:
        if cdl:
            item.SetCDL(cdl)
        if lut_local:
            item.GetNodeGraph().SetLUT(1, lut_local)
    timeline.SetTrackName("video", 1, "MONTAJE")
    project.SetCurrentTimeline(timeline)
    resolve.GetProjectManager().SaveProject()
    resolve.OpenPage("color")
    notes.append("El grafismo (overlays) no está en la timeline: se añade como capa al renderizar el master.")
    return ResolveSession(project=name, timeline=tl_name, width=w, height=h, fps=fps,
                          overlays=list(recipe.get("overlays") or []), master_path=master.path if master else "",
                          notes=notes)


@activity.defn
def render_resolve_session(i: ResolveSessionInput) -> TaskResult:
    """Renderiza la timeline de la sesión a un intermedio (DNxHR HQX / ProRes 422 HQ + PCM 24 bit) y lo sube a
    silver. El master de entrega lo hace después render.master (ffmpeg) desde este intermedio: misma medida,
    mismo perfil y el grafismo como capa."""
    if i.session is None:
        raise ValueError("Falta la sesión preparada")
    s, d = i.session, i.deliverable
    resolve = _resolve()
    pm = resolve.GetProjectManager()
    project = pm.LoadProject(s.project) or pm.GetCurrentProject()
    if project is None or project.GetName() != s.project:
        raise RuntimeError(f"No se pudo abrir el proyecto '{s.project}' en Resolve")
    tl = _timeline_by_name(project, s.timeline)
    if tl is None:
        raise ValueError(f"La timeline '{s.timeline}' ya no está en '{s.project}'")
    while project.IsRenderingInProgress():        # alguien está renderizando a mano: se espera, no se pisa
        activity.heartbeat("esperando a otro render")
        time.sleep(10)
    project.SetCurrentTimeline(tl)
    pm.SaveProject()
    codec = pick_codec(project.GetRenderCodecs("mov"))
    if not project.SetCurrentRenderFormatAndCodec("mov", codec):
        raise RuntimeError(f"Resolve no aceptó mov/{codec}")
    base_dir = str(PurePosixPath(s.master_path).parent) if s.master_path else \
        f"silver/{i.campaign_id}/{d.video_id}/{d.id}"
    out_path = f"{base_dir}/finishing-session/session_r{i.revision}.mov"
    with tempfile.TemporaryDirectory() as tmp:
        name = Path(out_path).stem
        project.SetRenderSettings({"SelectAllFrames": True, "TargetDir": tmp, "CustomName": name,
                                   "ExportVideo": True, "ExportAudio": True, "AudioCodec": "lpcm",
                                   "AudioBitDepth": 24})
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
        store = MediaStore()
        ref = store.put_file(files[0], out_path, i.branch, "video",
                             {"nle_project": s.project, "timeline": s.timeline, "codec": codec})
        store.commit(i.branch, f"[resolve-session] intermedio {out_path}", {"deliverable": d.id})
    return TaskResult(task_id="resolve-session", role=Role.FINISHING_EDITOR, status=TaskStatus.DONE,
                      summary=f"Sesión en Resolve renderizada ({codec}, {s.width}x{s.height} a {s.fps:g} fps)",
                      outputs=[ref])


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
    # Con preset de la estación (si se pide y existe) se usa tal cual. Si no, se renderiza un intermedio con un
    # códec validado (GetRenderCodecs) y el master sale de compose_master: mismo perfil y medida que sin NLE.
    preset = p.get("preset", "")
    via_intermediate = not (preset and project.LoadRenderPreset(preset))
    if preset and via_intermediate:
        activity.heartbeat(f"preset '{preset}' no existe: intermedio + ffmpeg")
    if via_intermediate:
        codec = pick_codec(project.GetRenderCodecs("mov"))
        if not project.SetCurrentRenderFormatAndCodec("mov", codec):
            raise RuntimeError(f"Resolve no aceptó mov/{codec}")
        preset = f"intermedio mov/{codec}"

    with tempfile.TemporaryDirectory() as tmp:
        name = Path(p["out_path"]).stem
        extra = {"ExportVideo": True, "ExportAudio": True, "AudioCodec": "lpcm", "AudioBitDepth": 24} \
            if via_intermediate else {}
        project.SetRenderSettings({"SelectAllFrames": True, "TargetDir": tmp, "CustomName": name, **extra})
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
        if via_intermediate:
            from studio.gfx.composite import compose_master
            master = Path(tmp) / "master.mp4"
            compose_master(files[0], [], platform_spec(p["platform"]), master)
            files = [master]
        ref = MediaStore().put_file(files[0], p["out_path"], job.branch, "video",
                                    {"nle_project": p["nle_project"], "timeline": p["timeline_name"],
                                     "preset": preset})
        MediaStore().commit(job.branch, f"[{job.requested_by}] render {p['out_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider="resolve", ok=True,
                            outputs=[ref], detail={"render_status": status})
