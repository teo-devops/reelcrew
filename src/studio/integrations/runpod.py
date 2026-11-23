"""ComfyUI en RunPod Serverless (endpoint con la imagen worker-comfyui): GPU bajo demanda.

    POST {base}/{endpoint}/run          {"input": {"workflow": <grafo API>, "images": [{name, image(base64)}]}}
      -> {"id", "status": "IN_QUEUE"}
    GET  {base}/{endpoint}/status/{id}  IN_QUEUE | IN_PROGRESS | COMPLETED | FAILED | CANCELLED | TIMED_OUT
      -> output.images = [{"filename", "type": "base64" | "s3_url", "data"}]
    POST {base}/{endpoint}/cancel/{id}

Usa las mismas plantillas que ComfyUI local (workflows/comfyui): mismo grafo, otra GPU.
"""

from __future__ import annotations

import asyncio
import base64
import random
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx

from studio.config import get_settings

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}


class RunPodError(Exception):
    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


def endpoint_for(family: str) -> str:
    s = get_settings()
    ep = {"video": s.runpod_endpoint_video, "voice": s.runpod_endpoint_voice}.get(family, s.runpod_endpoint_image)
    if not (s.runpod_api_key and ep):
        raise RunPodError(f"RunPod sin configurar para {family} (STUDIO_RUNPOD_API_KEY / _ENDPOINT_*)",
                          retryable=False)
    return ep


def image_input(local: Path) -> dict[str, str]:
    """Fichero de entrada para worker-comfyui (el campo se llama `images`, pero acepta cualquier fichero:
    lo deja tal cual en la carpeta input de ComfyUI; las plantillas de voz lo usan con audio)."""
    return {"name": local.name, "image": base64.b64encode(local.read_bytes()).decode()}


class RunPodComfy:
    def __init__(self, endpoint: str, transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        s = get_settings()
        self.base = f"{s.runpod_base_url.rstrip('/')}/{endpoint}"
        self._headers = {"Authorization": f"Bearer {s.runpod_api_key}"}
        self._transport = transport
        self._sleep = sleep

    def _client(self, timeout: float = 60) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self._transport, headers=self._headers)

    async def run(self, workflow: dict[str, Any], images: list[dict[str, str]]) -> str:
        payload: dict[str, Any] = {"input": {"workflow": workflow}}
        if images:
            payload["input"]["images"] = images
        delay = 2.0
        for _ in range(10):
            async with self._client(120) as c:
                r = await c.post(f"{self.base}/run", json=payload)
            if r.status_code in (429, 502, 503, 504):     # límite o caída momentánea: backoff
                await self._sleep(delay + random.random())
                delay = min(delay * 2, 60)
                continue
            self._raise(r)
            return r.json()["id"]
        raise RunPodError("RunPod no admitió el job tras varios intentos", retryable=True)

    async def wait(self, job_id: str, on_poll: Callable[[dict[str, Any]], None] | None = None,
                   timeout_s: float = 3 * 3600) -> dict[str, Any]:
        delay, waited = 2.0, 0.0
        while waited < timeout_s:
            async with self._client() as c:
                r = await c.get(f"{self.base}/status/{job_id}")
            if r.status_code in (429, 502, 503, 504):
                await self._sleep(delay)
                waited += delay
                continue
            self._raise(r)
            st = r.json()
            on_poll and on_poll(st)
            if st.get("status") in TERMINAL:
                return st        # el que llama decide: COMPLETED -> salidas; FAILED/TIMED_OUT -> regenerar
            await self._sleep(delay + random.random())
            waited += delay
            delay = min(delay * 1.5, 15.0)
        raise RunPodError(f"RunPod no terminó en {timeout_s:.0f}s", retryable=True)

    async def cancel(self, job_id: str) -> None:
        async with self._client() as c:
            await c.post(f"{self.base}/cancel/{job_id}")

    async def save_outputs(self, output: dict[str, Any], dest_dir: Path,
                           on_chunk: Callable[[], None] | None = None) -> list[Path]:
        """Guarda las salidas (base64 o URL) en disco. Admite el formato actual y el antiguo."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        files: list[Path] = []
        items = output.get("images") or []
        if isinstance(output.get("message"), str):      # formato antiguo: una imagen base64 en message
            items = [{"filename": "output.png", "type": "base64", "data": output["message"]}]
        for i, it in enumerate(items):
            name = Path(it.get("filename") or f"output_{i}.png").name
            p = dest_dir / name
            if it.get("type") == "s3_url" or str(it.get("data", "")).startswith("http"):
                async with httpx.AsyncClient(timeout=900, transport=self._transport) as c, \
                        c.stream("GET", it["data"]) as r:
                    r.raise_for_status()
                    with p.open("wb") as f:
                        async for chunk in r.aiter_bytes(1 << 20):
                            f.write(chunk)
                            on_chunk and on_chunk()
            else:
                p.write_bytes(base64.b64decode(it["data"]))
            files.append(p)
        if not files:
            raise RunPodError(f"RunPod terminó sin salidas: {list(output)}", retryable=False)
        return files

    @staticmethod
    def _raise(r: httpx.Response) -> None:
        if r.is_success:
            return
        if r.status_code in (401, 403):
            raise RunPodError(f"RunPod rechaza la API key ({r.status_code})", retryable=False)
        raise RunPodError(f"RunPod {r.status_code}: {r.text[:500]}",
                          retryable=r.status_code >= 500 or r.status_code == 429)
