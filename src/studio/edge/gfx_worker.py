"""Adaptadores de grafismo (capacidad `gfx.overlay`) y del master sin NLE (`render.master`, proveedor ffmpeg).

  render_overlay_reelkit      cola studio-media   overlay con alfa u hoja de contacto (cairo, determinista)
  render_overlay_hyperframes  cola gfx-html       overlay con alfa desde un proyecto HyperFrames (Node + Chromium)
  render_master_ffmpeg        cola studio-media   base intacta + overlays -> master de plataforma, una compresión

Todos leen y escriben en el medallón (lakeFS): nada sale de silver sin commit.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from temporalio import activity

from studio.config import get_settings
from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult
from studio.platforms import platform_spec


def _get(store: MediaStore, path: str, branch: str, work: Path) -> Path:
    activity.heartbeat(path)
    return store.get_file(AssetRef(layer=layer_of(path), path=path, branch=branch), work / "in" / path)


@activity.defn
def render_overlay_reelkit(job: CapabilityJob) -> CapabilityResult:
    """params: plan_path, out_path, mode (overlay|stills), format (mov|webm), base_path + times (stills) y, para
    dibujar a la resolución de entrega, platform (resolución de platforms.yaml) y fps (el del master)."""
    from studio.gfx.render import contact_sheet, render_overlay

    p = job.params
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        plan = json.loads(_get(store, p["plan_path"], job.branch, work).read_text(encoding="utf-8"))
        if plan.get("engine", "reelkit") != "reelkit":
            raise ValueError(f"El plan {p['plan_path']} es de motor '{plan.get('engine')}', no reelkit")
        if p.get("mode", "overlay") == "stills":
            base = _get(store, p["base_path"], job.branch, work)
            out = contact_sheet(plan, base, [float(t) for t in p["times"]], work / "contact.png")
            ref = store.put_file(out, p["out_path"], job.branch, "image", {"plan": p["plan_path"], "stills": True})
            detail = {"times": p["times"]}
        else:
            fmt = p.get("format", "mov")
            size = tuple(platform_spec(p["platform"])["resolution"]) if p.get("platform") else None
            out = render_overlay(plan, work / f"overlay.{fmt}", fmt, fps=float(p.get("fps") or plan.get("fps", 30)),
                                 heartbeat=activity.heartbeat, size=size)
            ref = store.put_file(out, p["out_path"], job.branch, "video",
                                 {"plan": p["plan_path"], "alpha": True, "engine": "reelkit"})
            detail = {"format": fmt, "duration_s": plan["timeline"]["duration"], "template": plan["template"],
                      "size": list(size or (1080, 1920))}
        store.commit(job.branch, f"[{job.requested_by}] gfx {p.get('mode', 'overlay')} {p['out_path']}",
                     {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "reelkit",
                            ok=True, outputs=[ref], detail=detail)


def _inject_brand(proj: Path, ref: object, store: MediaStore, work: Path) -> None:
    """Copia brand.css y las tipografías del kit fijado al proyecto y lo enlaza desde index.html.
    Las plantillas usan var(--brand-*): el kit cambia sin tocar la plantilla."""
    from studio.brand.css import brand_css
    from studio.brand.library import asset_ref, load_kit
    from studio.gfx.brand import parse_ref

    kit_id, version = parse_ref(ref)
    kit = load_kit(kit_id, version or None, store)
    fonts = proj / "fonts"
    for f in kit.font_files:
        if f.file and kit.version:
            fonts.mkdir(exist_ok=True)
            store.get_file(asset_ref(kit, "fonts", f.file), fonts / f.file)
    (proj / "brand.css").write_text(brand_css(kit), encoding="utf-8")
    index = proj / "index.html"
    if index.exists():
        html = index.read_text(encoding="utf-8")
        if "brand.css" not in html:
            link = '<link rel="stylesheet" href="brand.css">'
            html = html.replace("</head>", f"  {link}\n</head>", 1) if "</head>" in html else link + "\n" + html
            index.write_text(html, encoding="utf-8")


@activity.defn
def render_overlay_hyperframes(job: CapabilityJob) -> CapabilityResult:
    """params: project (carpeta en workflows/hyperframes/ o ruta lakeFS de un .zip), out_path, format (mov|webm),
    brand ({id, version} o "id@N": inyecta brand.css y las tipografías del kit).

    El proyecto debe tener raíz transparente y lienzo 1080x1920 (skill tool-hyperframes)."""
    p = job.params
    fmt = p.get("format", "mov")
    if fmt not in ("mov", "webm"):
        raise ValueError("HyperFrames: solo mov/webm conservan el alfa")
    store = MediaStore()
    cli = os.environ.get("STUDIO_HYPERFRAMES_BIN", "hyperframes")
    env = {**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1"}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        proj = work / "project"
        src = p["project"]
        repo_dir = get_settings().repo_root / "workflows" / "hyperframes" / src
        if repo_dir.is_dir():
            shutil.copytree(repo_dir, proj)
        else:
            shutil.unpack_archive(str(_get(store, src, job.branch, work)), proj)
        if p.get("brand"):
            _inject_brand(proj, p["brand"], store, work)
        out = work / f"overlay.{fmt}"
        activity.heartbeat("render")
        r = subprocess.run([cli, "render", str(proj), "--format", fmt, "--fps", str(p.get("fps", 30)),
                            "--quality", "delivery", "--output", str(out), "--quiet"],
                           capture_output=True, text=True, env=env, timeout=3 * 3600)
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(f"HyperFrames render falló: {r.stderr[-2000:]}")
        ref = store.put_file(out, p["out_path"], job.branch, "video",
                             {"project": src, "alpha": True, "engine": "hyperframes"})
        store.commit(job.branch, f"[{job.requested_by}] gfx hyperframes {p['out_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "hyperframes",
                            ok=True, outputs=[ref], detail={"format": fmt})


@activity.defn
def render_master_ffmpeg(job: CapabilityJob) -> CapabilityResult:
    """params: base_path (bronze/silver), overlays [{path, start}], platform, out_path y, en el acabado sin
    NLE, look (inline) o look_path (look_v1.json del colorist): {"lut": ruta .cube del lago, "eq": {...}}."""
    from studio.gfx.composite import compose_master

    p = job.params
    spec = platform_spec(p["platform"])
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        base = _get(store, p["base_path"], job.branch, work)
        overlays = [{"file": _get(store, o["path"], job.branch, work), "start": float(o.get("start", 0))}
                    for o in p.get("overlays", [])]
        look = dict(p.get("look") or {})
        if p.get("look_path"):
            look = {**json.loads(_get(store, p["look_path"], job.branch, work).read_text("utf-8")), **look}
        if look.get("lut"):
            from studio.edge.inputs import fetch_input  # la LUT de marca vive en main (bronze/_brand)
            look["lut"] = str(fetch_input(store, look["lut"], job.branch, work / "in" / look["lut"]))
        activity.heartbeat("compose")
        m = compose_master(base, overlays, spec, work / "master.mp4", look=look or None)
        from studio.platforms import spec_problems
        m["problems"] = spec_problems(m, spec, source_fps=m.get("source_fps"))   # el QA decide; aquí se anota
        if abs(m["duration_s"] - m["base_duration_s"]) > 0.15:
            raise ValueError(f"La base no quedó intacta: duración {m['duration_s']}s vs {m['base_duration_s']}s")
        ref = store.put_file(work / "master.mp4", p["out_path"], job.branch, "video",
                             {"base": p["base_path"], "overlays": [o["path"] for o in p.get("overlays", [])],
                              "look": p.get("look_path", "inline" if p.get("look") else ""),
                              "platform": p["platform"],
                              **{k: str(v) for k, v in m.items() if k != "problems"}})
        store.commit(job.branch, f"[{job.requested_by}] master {p['platform']} {p['out_path']}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "ffmpeg",
                            ok=True, outputs=[ref], detail=m)


MEDIA_ACTIVITIES = (render_overlay_reelkit, render_master_ffmpeg)


def main() -> None:
    """Worker de la cola gfx-html (Node 22 + Chromium + CLI de HyperFrames): solo renders HTML."""
    import asyncio
    import logging

    from studio.orchestrator.worker import run_worker

    logging.basicConfig(level=logging.INFO)
    os.environ.setdefault("HYPERFRAMES_NO_TELEMETRY", "1")
    queue = os.environ.get("STUDIO_WORKER_QUEUE", get_settings().queue_gfx_html)
    asyncio.run(run_worker(queue, [render_overlay_hyperframes], with_workflows=False,
                           max_concurrent_activities=int(os.environ.get("STUDIO_WORKER_CONCURRENCY", "1"))))


if __name__ == "__main__":
    main()
