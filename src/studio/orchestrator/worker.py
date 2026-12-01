"""Workers de Temporal. El mismo código sirve para todas las colas; cada tipo de máquina registra
solo las activities (adaptadores) que puede ejecutar:

  studio-agents  (cluster)       workflows + activities de agentes
  studio-media   (cluster)       activities de agentes + ffmpeg (timeline.preview)
  resolve-edge   (workstation)   agentes de acabado + conform/render en la NLE   -> studio-resolve-edge
  comfy-image/-video/-voice (GPU) generación                                     -> studio-comfy-edge
  gfx-html       (cluster)       overlays HTML con HyperFrames (gfx.overlay)     -> studio-gfx-html
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.service import TLSConfig
from temporalio.worker import Worker

from studio import telemetry
from studio.config import Settings, get_settings
from studio.platforms import capabilities, platforms, review, routing

log = logging.getLogger("studio.worker")


def _pem(value: str) -> bytes | None:
    """Certificado o clave: contenido PEM (p.ej. desde un Secret como variable) o ruta a fichero."""
    if not value:
        return None
    if value.lstrip().startswith("-----BEGIN"):
        return value.encode()
    return Path(value).read_bytes()


def connect_kwargs(s: Settings) -> dict[str, Any]:
    """TLS / API key para Temporal Cloud o un Temporal propio con mTLS (despliegue híbrido)."""
    kw: dict[str, Any] = {}
    if s.temporal_api_key:
        kw["api_key"] = s.temporal_api_key
        kw["tls"] = True
    if bool(s.temporal_tls_cert) != bool(s.temporal_tls_key):
        raise ValueError("mTLS de Temporal: STUDIO_TEMPORAL_TLS_CERT y STUDIO_TEMPORAL_TLS_KEY van juntos")
    if s.temporal_tls or s.temporal_tls_cert:
        kw["tls"] = TLSConfig(client_cert=_pem(s.temporal_tls_cert), client_private_key=_pem(s.temporal_tls_key),
                              server_root_ca_cert=_pem(s.temporal_tls_ca),
                              domain=s.temporal_tls_server_name or None)
    return kw


async def connect() -> Client:
    s = get_settings()
    return await Client.connect(s.temporal_address, namespace=s.temporal_namespace,
                                data_converter=pydantic_data_converter,
                                interceptors=telemetry.interceptors(),   # propaga la traza a workflows/activities
                                **connect_kwargs(s))


def _check_llm() -> None:
    from studio import llm
    issues = llm.check()
    for i in issues:
        log.warning("LLM: %s", i)
    if any(i.startswith("ERROR") for i in issues):
        raise SystemExit("Configuración de LLM inválida: " + "; ".join(i for i in issues if i.startswith("ERROR")))


def _warm_config() -> None:
    # Carga la config ANTES de ejecutar workflows: dentro del workflow solo hay lookups en memoria.
    routing(), capabilities(), platforms(), review()


async def run_worker(queue: str, activities: Sequence[Callable], with_workflows: bool,
                     max_concurrent_activities: int = 8) -> None:
    from studio.orchestrator.references import ReferenceWorkflow
    from studio.orchestrator.voice_batch import VoiceBatchWorkflow
    from studio.orchestrator.workflows import CampaignWorkflow, CapabilityJobWorkflow, DeliverableWorkflow

    _warm_config()
    _check_llm()
    telemetry.setup_tracing(f"studio-worker-{queue}")
    client = await connect()
    worker = Worker(
        client,
        task_queue=queue,
        workflows=([CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow, VoiceBatchWorkflow, ReferenceWorkflow]
                   if with_workflows else []),
        activities=list(activities),
        activity_executor=ThreadPoolExecutor(max(max_concurrent_activities, 1)),
        max_concurrent_activities=max_concurrent_activities,
        graceful_shutdown_timeout=timedelta(seconds=int(os.environ.get("STUDIO_WORKER_GRACE_S", "240"))),
    )
    log.info("worker cola=%s workflows=%s activities=%s", queue, with_workflows,
             [getattr(a, "__name__", str(a)) for a in activities])
    # Apagado ordenado (SIGTERM de Kubernetes/Docker): deja de tomar trabajo y espera a que terminen
    # las activities en curso hasta graceful_shutdown_timeout; lo que no acabe se reintenta en otro worker.
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.ensure_future(worker.shutdown()))
        except (NotImplementedError, RuntimeError):   # Windows / hilo no principal
            pass
    await worker.run()


def main() -> None:
    from studio.edge.benchmark_worker import measure_reference_job
    from studio.edge.color_worker import color_check_ffmpeg
    from studio.edge.frame_worker import extract_frame_ffmpeg
    from studio.edge.gfx_worker import MEDIA_ACTIVITIES
    from studio.edge.transcribe_worker import transcribe_whisper
    from studio.edge.voice_worker import VOICE_MEDIA_ACTIVITIES
    from studio.orchestrator.activities import ALL_ACTIVITIES
    from studio.timeline.ffmpeg_conform import conform_master_ffmpeg, conform_otio_ffmpeg

    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    queue = os.environ.get("STUDIO_WORKER_QUEUE", s.queue_agents)
    media = [conform_otio_ffmpeg, conform_master_ffmpeg, extract_frame_ffmpeg, color_check_ffmpeg, transcribe_whisper,
             measure_reference_job,
             *MEDIA_ACTIVITIES, *VOICE_MEDIA_ACTIVITIES]
    acts = list(ALL_ACTIVITIES) + (media if queue == s.queue_media else [])
    asyncio.run(run_worker(queue, acts, with_workflows=(queue == s.queue_agents),
                           max_concurrent_activities=int(os.environ.get("STUDIO_WORKER_CONCURRENCY", "8"))))


if __name__ == "__main__":
    main()
