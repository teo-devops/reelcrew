"""Worker edge de GPU: vive JUNTO a ComfyUI (misma máquina o mismo pod) y ejecuta jobs gen.*.

Por qué junto a la GPU y no "llamar a ComfyUI desde el cluster":
- PULL: solo toma un job cuando termina el anterior -> nunca satura la VRAM ni pisa a un artista.
- localhost: sin red entre orquestador y GPU; las salidas suben del disco local directo a lakeFS.
- Durable: si la máquina se reinicia, Temporal reintenta el job en otra GPU de la misma cola.
- Modelos calientes: una cola por familia (comfy-image / comfy-video / comfy-voice) => cada instancia
  repite el mismo tipo de modelo y no recarga pesos entre jobs.

Arranque (máquina GPU dedicada):
    STUDIO_WORKER_QUEUE=comfy-video STUDIO_COMFYUI_URL=http://127.0.0.1:8188 studio-comfy-edge
Varias GPUs en una máquina: una instancia de ComfyUI por GPU (CUDA_VISIBLE_DEVICES) + un worker cada una.
La voz cabe en ~8 GB: puede compartir instancia de ComfyUI con imagen (un segundo worker con
STUDIO_WORKER_QUEUE=comfy-voice contra la misma URL; ComfyUI serializa los jobs de ambos).
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import Path

from temporalio import activity

from studio.config import get_settings
from studio.edge.inputs import fetch_input, input_filename, job_inputs, kind_of
from studio.integrations.comfyui import ComfyUI, output_files, render_template
from studio.medallion import silver_path
from studio.medallion.store import MediaStore
from studio.models import AssetRef, CapabilityJob, CapabilityResult


@activity.defn
async def comfy_generate(job: CapabilityJob) -> CapabilityResult:
    p = job.params
    template, params = p["template"], dict(p.get("params", {}))
    s = get_settings()
    # comfy-remote: la misma activity contra un ComfyUI en la nube (RunPod Pod, Modal, VM con GPU)
    comfy = ComfyUI(s.comfyui_remote_url) if job.provider == "comfy-remote" else ComfyUI()
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        for param, src in job_inputs(job).items():   # imagen de entrada, voz de referencia, locución guía...
            local = fetch_input(store, src, job.branch, Path(tmp) / "in" / input_filename(job, param, src))
            params[param] = await comfy.upload_input(local)
        prompt_id = await comfy.submit(render_template(template, params))

        # heartbeat mientras genera: si el worker muere, Temporal lo detecta en minutos
        waiter = asyncio.create_task(comfy.wait(prompt_id))
        while not waiter.done():
            activity.heartbeat({"prompt_id": prompt_id})
            await asyncio.wait({waiter}, timeout=20)
        outputs = waiter.result()

        refs: list[AssetRef] = []
        for f in output_files(outputs):
            local = await comfy.download(f, Path(tmp) / "out")
            kind = kind_of(local)
            dst = silver_path(job.project, p["asset_id"], f"genai/{job.id}/{local.name}")
            refs.append(store.put_file(local, dst, job.branch, kind, {
                "template": template, "params": params, "seed": params.get("seed"),
                "requested_by": job.requested_by, "provider": job.provider,
                **({"voice": p["voice"]} if p.get("voice") else {}),   # voz de la biblioteca (id + versión)
                "gpu_host": comfy.base if job.provider == "comfy-remote" else os.uname().nodename}))
        store.commit(job.branch, f"[{job.requested_by}] {job.capability} {template} ({job.id})",
                     {"job": job.id, "template": template})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "",
                            ok=bool(refs), outputs=refs, detail={"prompt_id": prompt_id})


def main() -> None:
    from studio.orchestrator.worker import run_worker

    logging.basicConfig(level=logging.INFO)
    queue = os.environ.get("STUDIO_WORKER_QUEUE", "comfy-image")
    logging.info("ComfyUI edge: cola=%s comfy=%s", queue, get_settings().comfyui_url)
    # 1 job a la vez por GPU: ComfyUI ya serializa; así la cola de Temporal es la cola real.
    asyncio.run(run_worker(queue, activities=[comfy_generate], with_workflows=False,
                           max_concurrent_activities=1))


if __name__ == "__main__":
    main()
