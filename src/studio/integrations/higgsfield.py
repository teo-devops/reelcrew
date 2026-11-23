"""Cliente de la API de Higgsfield (generación de imagen y vídeo en la nube, de pago por uso).

Ojo: la API es un producto aparte del plan web de higgsfield.ai, con saldo y claves propias
(console.higgsfield.ai). Lo generado en el plan web se trae a la plataforma ingiriéndolo en bronze.

Ciclo de una petición (docs.higgsfield.ai):
  POST {base}/{modelo}            Authorization: Key <id>:<secret> · Idempotency-Key
     -> {request_id, status_url, cancel_url, status: queued}
  GET  status_url                  queued | in_progress | completed | failed | nsfw | canceled
     -> completed: images[].url | video.url | audio.url | audios[].url (+ expires_at)
  429 account_queue_full -> esperar Retry-After y reenviar con la MISMA Idempotency-Key
  503 admission_control_unavailable -> reintentar con backoff
Las salidas caducan (7 días por defecto): se copian a silver en cuanto terminan.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx

from studio.config import get_settings

TERMINAL = {"completed", "failed", "nsfw", "canceled"}
CONTENT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
                 ".gif": "image/gif", ".mp4": "video/mp4", ".wav": "audio/wav"}


class HiggsfieldError(Exception):
    def __init__(self, message: str, *, retryable: bool, kind: str = "error") -> None:
        super().__init__(message)
        self.retryable = retryable
        self.kind = kind            # error | nsfw | config | budget


def build_body(manifest: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Cuerpo de la petición desde la plantilla: valores fijos aprobados + parámetros expuestos."""
    body: dict[str, Any] = dict(manifest.get("fixed") or {})
    for name, spec in (manifest.get("params") or {}).items():
        value = params.get(name, spec.get("default"))
        if value is None:
            if spec.get("required"):
                raise HiggsfieldError(f"Parámetro requerido '{name}'", retryable=False, kind="config")
            continue
        _set(body, spec.get("target", name), value)
    return body


def _set(d: dict[str, Any], dotted: str, value: Any) -> None:
    keys = dotted.split(".")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def output_urls(status: dict[str, Any]) -> list[tuple[str, str]]:
    """[(kind, url)] de una respuesta `completed`, en orden estable."""
    out: list[tuple[str, str]] = []
    for item in status.get("images") or []:
        out.append(("image", item["url"]))
    if isinstance(status.get("video"), dict):
        out.append(("video", status["video"]["url"]))
    for item in status.get("videos") or []:
        out.append(("video", item["url"]))
    if isinstance(status.get("audio"), dict):
        out.append(("audio", status["audio"]["url"]))
    for item in status.get("audios") or []:
        out.append(("audio", item["url"]))
    for k in ("mov", "zip"):
        if isinstance(status.get(k), dict):
            out.append(("video" if k == "mov" else "other", status[k]["url"]))
    seen: set[str] = set()
    return [(k, u) for k, u in out if not (u in seen or seen.add(u))]  # type: ignore[func-returns-value]


def _retry_after(r: httpx.Response, default: float) -> float:
    try:
        return float(r.headers.get("Retry-After") or r.json().get("retry_after_seconds") or default)
    except Exception:  # noqa: BLE001
        return default


class Higgsfield:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        s = get_settings()
        if not (s.higgsfield_api_key_id and s.higgsfield_api_key_secret):
            raise HiggsfieldError("Higgsfield sin claves de API (STUDIO_HIGGSFIELD_API_KEY_ID/_SECRET)",
                                  retryable=False, kind="config")
        self.base = s.higgsfield_base_url.rstrip("/")
        self._auth = {"Authorization": f"Key {s.higgsfield_api_key_id}:{s.higgsfield_api_key_secret}"}
        self._transport = transport
        self._sleep = sleep

    def _client(self, timeout: float = 60, auth: bool = True) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self._transport, headers=self._auth if auth else None)

    async def upload(self, local: Path) -> str:
        """Sube un fichero de entrada y devuelve su public_url (para image_url, video_url…)."""
        ctype = CONTENT_TYPES.get(local.suffix.lower())
        if not ctype:
            raise HiggsfieldError(f"Tipo de entrada no admitido por Higgsfield: {local.suffix}",
                                  retryable=False, kind="config")
        async with self._client() as c:
            r = await c.post(f"{self.base}/files/generate-upload-url", json={"content_type": ctype})
            self._raise(r)
            info = r.json()
        # Al almacenamiento presignado NO se le mandan las credenciales de Higgsfield.
        async with self._client(timeout=600, auth=False) as c:
            headers = {"Content-Type": ctype, **(info.get("upload_headers") or {})}
            r = await c.put(info["upload_url"], content=local.read_bytes(), headers=headers)
            r.raise_for_status()
        return info["public_url"]

    async def submit(self, model: str, body: dict[str, Any], idempotency_key: str,
                     on_wait: Callable[[str], None] | None = None) -> dict[str, Any]:
        """Envía; ante cola llena (429) o admisión caída (503) espera y reenvía con la misma clave."""
        backoff = 2.0
        for _ in range(30):
            async with self._client() as c:
                r = await c.post(f"{self.base}/{model.strip('/')}", json=body,
                                 headers={"Idempotency-Key": idempotency_key})
            if r.status_code == 429:
                wait = _retry_after(r, 10)
                on_wait and on_wait(f"cola de Higgsfield llena: espera {wait:.0f}s")
                await self._sleep(wait)
                continue
            if r.status_code == 503:
                on_wait and on_wait("admisión de Higgsfield no disponible: reintento")
                await self._sleep(backoff + random.random())
                backoff = min(backoff * 2, 60)
                continue
            self._raise(r)
            return r.json()
        raise HiggsfieldError("Higgsfield no admitió la petición tras muchos intentos", retryable=True)

    async def wait(self, status_url: str, on_poll: Callable[[dict[str, Any]], None] | None = None,
                   timeout_s: float = 3 * 3600) -> dict[str, Any]:
        """Sondea con backoff (2 s -> 15 s, con jitter) hasta un estado terminal."""
        delay, waited = 2.0, 0.0
        while waited < timeout_s:
            async with self._client() as c:
                r = await c.get(status_url)
            if r.status_code in (429, 502, 503, 504):
                wait = _retry_after(r, delay)
                await self._sleep(wait)
                waited += wait
                continue
            self._raise(r)
            st = r.json()
            on_poll and on_poll(st)
            if st.get("status") in TERMINAL:
                return st
            await self._sleep(delay + random.random())
            waited += delay
            delay = min(delay * 1.5, 15.0)
        raise HiggsfieldError(f"La petición no terminó en {timeout_s:.0f}s", retryable=True)

    async def cancel(self, cancel_url: str) -> None:
        async with self._client() as c:
            await c.post(cancel_url)       # solo cancela si sigue en cola; si no, Higgsfield lo ignora

    async def download(self, url: str, dest: Path, on_chunk: Callable[[], None] | None = None) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        async with self._client(timeout=900, auth=False) as c, c.stream("GET", url) as r:
            r.raise_for_status()
            with dest.open("wb") as f:
                async for chunk in r.aiter_bytes(1 << 20):
                    f.write(chunk)
                    on_chunk and on_chunk()      # heartbeat durante descargas largas
        return dest

    @staticmethod
    def _raise(r: httpx.Response) -> None:
        if r.is_success:
            return
        try:
            detail = r.json()
        except Exception:  # noqa: BLE001
            detail = r.text[:500]
        if r.status_code in (401, 403):
            raise HiggsfieldError(f"Higgsfield rechaza las credenciales ({r.status_code}): {detail}",
                                  retryable=False, kind="config")
        if r.status_code == 402:
            raise HiggsfieldError(f"Higgsfield: saldo insuficiente en la cuenta de API: {detail}",
                                  retryable=False, kind="budget")
        retryable = r.status_code >= 500 or bool(isinstance(detail, dict) and detail.get("retryable"))
        raise HiggsfieldError(f"Higgsfield {r.status_code}: {detail}", retryable=retryable)


def set_path(d: dict[str, Any], dotted: str, value: Any) -> None:
    _set(d, dotted, value)


def check_status(st: dict[str, Any]) -> None:
    """Traduce un estado terminal no satisfactorio a error."""
    s = st.get("status")
    if s == "nsfw":
        raise HiggsfieldError("Moderación de Higgsfield rechazó la entrada o la salida (nsfw)",
                              retryable=False, kind="nsfw")
    if s == "failed":
        raise HiggsfieldError(f"La generación falló en Higgsfield: {st.get('error')}", retryable=True)
    if s == "canceled":
        raise HiggsfieldError("La petición se canceló en Higgsfield", retryable=False)
