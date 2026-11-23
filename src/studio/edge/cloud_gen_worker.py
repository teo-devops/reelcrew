"""Worker `gen-cloud`: generación en servicios de la nube (Higgsfield, RunPod Serverless).

No necesita GPU: corre en el cluster (CPU) y habla con la API del proveedor. La concurrencia la limita
la cuenta del proveedor, no esta máquina.

    STUDIO_WORKER_QUEUE=gen-cloud studio-cloud-gen
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from temporalio import activity
from temporalio.exceptions import ApplicationError

from studio.config import get_settings
from studio.edge.inputs import fetch_input, input_filename, job_inputs, kind_of
from studio.integrations.comfyui import render_template
from studio.integrations.higgsfield import (
    Higgsfield,
    HiggsfieldError,
    build_body,
    check_status,
    output_urls,
    set_path,
)
from studio.integrations.runpod import RunPodComfy, RunPodError, endpoint_for, image_input
from studio.integrations.templates import load_manifest, template_family
from studio.medallion import silver_path
from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult

log = logging.getLogger("studio.cloud-gen")
_hf_slots: asyncio.Semaphore | None = None
MAX_GENERATIONS = 3      # generaciones nuevas por job si el proveedor devuelve failed/canceled


def _slots() -> asyncio.Semaphore:
    global _hf_slots
    if _hf_slots is None:
        _hf_slots = asyncio.Semaphore(max(get_settings().higgsfield_concurrency, 1))
    return _hf_slots


async def _acquire(sem: asyncio.Semaphore, beat: Callable[[], None]) -> None:
    """Espera turno dando señales de vida: un job en cola no debe parecer muerto a Temporal."""
    while True:
        try:
            await asyncio.wait_for(sem.acquire(), timeout=30)
            return
        except TimeoutError:
            beat()


def _cancel_requested() -> bool:
    """Solo se cancela en el proveedor si el workflow lo pidió (no por timeout, caída o reinicio):
    en esos casos el reintento retoma la misma petición y no se pierde lo pagado."""
    d = activity.cancellation_details()
    return bool(d and d.cancel_requested)


def _retry_if_shutdown() -> None:
    """Apagado del worker con la generación en curso: fallo reintentable (otro worker retoma la misma
    petición desde el heartbeat), no una cancelación."""
    d = activity.cancellation_details()
    if d and d.worker_shutdown and not d.cancel_requested:
        raise ApplicationError("Worker apagándose: se retoma en otro worker", type="WorkerShutdown")


def _state() -> dict[str, Any]:
    prev = activity.info().heartbeat_details
    return dict(prev[0]) if prev and isinstance(prev[0], dict) else {}


def _app_error(e: HiggsfieldError | RunPodError) -> ApplicationError:
    kind = getattr(e, "kind", "error")
    return ApplicationError(str(e), type="ContentRejected" if kind == "nsfw" else type(e).__name__,
                            non_retryable=not e.retryable)


def _input(job: CapabilityJob, store: MediaStore, tmp: Path) -> Path | None:
    src = job.params.get("input_asset_path")
    if not src:
        return None
    return store.get_file(AssetRef(layer=layer_of(src), path=src, branch=job.branch), tmp / Path(src).name)


def _save(store: MediaStore, job: CapabilityJob, files: list[tuple[str, Path]], meta: dict[str, Any]) -> list[AssetRef]:
    p = job.params
    refs = [store.put_file(local, silver_path(job.project, p["asset_id"], f"genai/{job.id}/{local.name}"),
                           job.branch, kind, {**meta, "template": p["template"], "params": p.get("params", {}),
                                              "requested_by": job.requested_by, "provider": job.provider,
                                              **({"voice": p["voice"]} if p.get("voice") else {})})
            for kind, local in files]
    store.commit(job.branch, f"[{job.requested_by}] {job.capability} {p['template']} via {job.provider} ({job.id})",
                 {"job": job.id, "template": p["template"], "provider": job.provider or ""})
    return refs


# ---------------------------------------------------------------- Higgsfield
@activity.defn
async def higgsfield_generate(job: CapabilityJob) -> CapabilityResult:
    """Idempotente frente a caídas: el estado {gen, req, input_url} viaja en el heartbeat.

    - La Idempotency-Key es `{job.id}-{gen}`: un reintento tras caer el worker reenvía con la MISMA clave
      (Higgsfield devuelve la misma petición, no cobra otra).
    - `gen` solo sube cuando el proveedor devuelve failed/canceled: entonces se pide una generación nueva
      dentro del mismo intento (hasta MAX_GENERATIONS).
    - La imagen de entrada se sube una vez: su URL queda en el estado para no cambiar el cuerpo.
    """
    p = job.params
    manifest = load_manifest("higgsfield", p["template"])
    model = (manifest.get("model") or "").strip()
    if not model or "<" in model:
        raise ApplicationError(f"Plantilla higgsfield/{p['template']}: falta `model` (copia la ruta del modelo "
                               "desde console.higgsfield.ai)", type="ConfigError", non_retryable=True)
    est = float(manifest.get("est_usd", 0) or 0)
    if est > get_settings().higgsfield_max_usd_per_job:
        raise ApplicationError(f"Coste estimado {est} USD supera STUDIO_HIGGSFIELD_MAX_USD_PER_JOB",
                               type="BudgetExceeded", non_retryable=True)
    input_target = ((manifest.get("inputs") or {}).get("input_image") or {}).get("target")
    if p.get("input_asset_path") and not input_target:
        raise ApplicationError(f"La plantilla higgsfield/{p['template']} no admite imagen de entrada",
                               type="ConfigError", non_retryable=True)
    store = MediaStore()
    state = _state()
    state.setdefault("gen", 0)

    def beat(*extra: Any) -> None:
        activity.heartbeat(dict(state), *extra)

    sem = _slots()
    try:
        hf = Higgsfield()
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            await _acquire(sem, beat)
            try:
                while True:
                    if not state.get("req"):
                        if state["gen"] >= MAX_GENERATIONS:
                            raise ApplicationError(f"Higgsfield falló {MAX_GENERATIONS} veces seguidas",
                                                   type="GenerationFailed", non_retryable=True)
                        body = build_body(manifest, dict(p.get("params", {})))
                        if input_target:
                            if not state.get("input_url"):
                                local = _input(job, store, tmp)
                                state["input_url"] = await hf.upload(local) if local else None
                                beat()          # misma URL en un reintento: mismo cuerpo con la misma clave
                            if state.get("input_url"):
                                set_path(body, input_target, state["input_url"])
                        state["req"] = await hf.submit(model, body, f"{job.id}-{state['gen']}",
                                                       on_wait=lambda m: beat(m))
                        beat()
                    req = state["req"]
                    try:
                        st = await hf.wait(req["status_url"], on_poll=lambda _st: beat())
                    except asyncio.CancelledError:
                        if _cancel_requested() and req.get("cancel_url"):
                            await asyncio.shield(hf.cancel(req["cancel_url"]))
                        _retry_if_shutdown()
                        raise
                    if st.get("status") in ("failed", "canceled"):
                        log.warning("job %s: Higgsfield %s (%s); nueva generación", job.id, st.get("status"),
                                    st.get("error"))
                        state.update(gen=state["gen"] + 1, req=None)
                        beat()
                        continue
                    break
            finally:
                sem.release()
            check_status(st)                       # nsfw -> ContentRejected (no reintentable)
            files: list[tuple[str, Path]] = []
            for i, (kind, url) in enumerate(output_urls(st)):
                ext = Path(url.split("?")[0]).suffix or (".mp4" if kind == "video" else ".png")
                files.append((kind, await hf.download(url, tmp / "out" / f"{i:02d}{ext}", on_chunk=beat)))
            if not files:
                raise HiggsfieldError("Higgsfield terminó sin salidas", retryable=False)
            refs = _save(store, job, files, {"model": model, "request_id": req["request_id"],
                                             "expires_at": st.get("expires_at"), "est_usd": est,
                                             "generation": state["gen"]})
    except (HiggsfieldError, RunPodError) as e:
        raise _app_error(e) from e
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "higgsfield",
                            ok=bool(refs), outputs=refs,
                            detail={"request_id": req["request_id"], "model": model, "est_usd": est,
                                    "generations": state["gen"] + 1})


# ---------------------------------------------------------------- RunPod Serverless (ComfyUI)
@activity.defn
async def runpod_comfy_generate(job: CapabilityJob) -> CapabilityResult:
    """Estado {gen, rid} en el heartbeat: tras una caída se retoma el mismo job de RunPod.
    RunPod no tiene clave de idempotencia: si el worker cae entre /run y el heartbeat, ese job se pierde
    (y se paga); el heartbeat va justo después de /run para que el hueco sea mínimo."""
    p = job.params
    params = dict(p.get("params", {}))
    store = MediaStore()
    state = _state()
    state.setdefault("gen", 0)

    def beat() -> None:
        activity.heartbeat(dict(state))

    try:
        rp = RunPodComfy(endpoint_for(template_family(p["template"])))
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            while True:
                if not state.get("rid"):
                    if state["gen"] >= MAX_GENERATIONS:
                        raise ApplicationError(f"RunPod falló {MAX_GENERATIONS} veces seguidas",
                                               type="GenerationFailed", non_retryable=True)
                    images: list[dict[str, str]] = []
                    for param, src in job_inputs(job).items():
                        local = fetch_input(store, src, job.branch, tmp / "in" / input_filename(job, param, src))
                        images.append(image_input(local))
                        params[param] = local.name   # el worker lo deja en la carpeta input de ComfyUI
                    state["rid"] = await rp.run(render_template(p["template"], params), images)
                    beat()
                rid = state["rid"]
                try:
                    st = await rp.wait(rid, on_poll=lambda _st: beat())
                except asyncio.CancelledError:
                    if _cancel_requested():
                        await asyncio.shield(rp.cancel(rid))
                    _retry_if_shutdown()
                    raise
                if st.get("status") != "COMPLETED":
                    log.warning("job %s: RunPod %s (%s); nueva generación", job.id, st.get("status"), st.get("error"))
                    state.update(gen=state["gen"] + 1, rid=None)
                    beat()
                    continue
                break
            saved = await rp.save_outputs(st.get("output") or {}, tmp / "out", on_chunk=beat)
            files = [(kind_of(f), f) for f in saved]
            refs = _save(store, job, files, {"runpod_job": rid, "gpu_host": "runpod-serverless",
                                             "generation": state["gen"]})
    except (HiggsfieldError, RunPodError) as e:
        raise _app_error(e) from e
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "runpod-serverless",
                            ok=bool(refs), outputs=refs, detail={"runpod_job": rid, "generations": state["gen"] + 1})


ACTIVITIES = [higgsfield_generate, runpod_comfy_generate]


def main() -> None:
    from studio.orchestrator.worker import run_worker

    logging.basicConfig(level=logging.INFO)
    queue = os.environ.get("STUDIO_WORKER_QUEUE", "gen-cloud")
    s = get_settings()
    log.info("gen-cloud: cola=%s higgsfield=%s runpod=%s", queue,
             bool(s.higgsfield_api_key_id), bool(s.runpod_api_key))
    asyncio.run(run_worker(queue, activities=ACTIVITIES, with_workflows=False,
                           max_concurrent_activities=int(os.environ.get("STUDIO_WORKER_CONCURRENCY", "16"))))


if __name__ == "__main__":
    main()
