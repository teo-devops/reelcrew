"""Cliente fino de la API HTTP de ComfyUI + plantillas de workflow versionadas en el repo.

Las plantillas viven en workflows/comfyui/<nombre>/:
  workflow.json   -> exportado desde ComfyUI con "Export (API)"
  manifest.yaml   -> qué parámetros expone y a qué nodo/input se mapean
Así los agentes NO editan grafos a ciegas: rellenan parámetros tipados de plantillas aprobadas.
"""

from __future__ import annotations

import asyncio
import copy
import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import yaml

from studio.config import get_settings


def templates_dir() -> Path:
    return get_settings().repo_root / "workflows" / "comfyui"


def list_templates() -> dict[str, dict[str, Any]]:
    out = {}
    for d in sorted(p for p in templates_dir().iterdir() if p.is_dir()):
        m = yaml.safe_load((d / "manifest.yaml").read_text(encoding="utf-8"))
        out[d.name] = {"description": m.get("description", ""), "family": m.get("family", "image"),
                       "params": m.get("params", {}),
                       "outputs": m.get("outputs", "images")}
    return out


def render_template(name: str, params: dict[str, Any]) -> dict[str, Any]:
    d = templates_dir() / name
    manifest = yaml.safe_load((d / "manifest.yaml").read_text(encoding="utf-8"))
    graph = json.loads((d / "workflow.json").read_text(encoding="utf-8"))
    g = copy.deepcopy(graph)
    for pname, spec in manifest.get("params", {}).items():
        value = params.get(pname, spec.get("default"))
        if value is None and spec.get("required"):
            raise ValueError(f"Parámetro requerido '{pname}' para plantilla '{name}'")
        if value is None:
            continue
        node, field = spec["target"].split(".", 1)
        g[node]["inputs"][field] = value
    return g


def parse_headers(raw: str) -> dict[str, str]:
    """"Authorization: Bearer x; X-Other: y" -> dict. Para ComfyUI detrás de un proxy con auth."""
    out: dict[str, str] = {}
    for part in (raw or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip()] = v.strip()
    return out


class ComfyUI:
    def __init__(self, base_url: str | None = None, headers: dict[str, str] | None = None) -> None:
        s = get_settings()
        self.base = (base_url or s.comfyui_url).rstrip("/")
        self.headers = headers if headers is not None else parse_headers(s.comfyui_headers)
        self.client_id = uuid.uuid4().hex

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, headers=self.headers)

    async def submit(self, graph: dict[str, Any]) -> str:
        async with self._client(60) as c:
            r = await c.post(f"{self.base}/prompt", json={"prompt": graph, "client_id": self.client_id})
            r.raise_for_status()
            return r.json()["prompt_id"]

    async def wait(self, prompt_id: str, timeout_s: int = 3600, poll_s: float = 3.0) -> dict[str, Any]:
        async with self._client(60) as c:
            for _ in range(int(timeout_s / poll_s)):
                r = await c.get(f"{self.base}/history/{prompt_id}")
                r.raise_for_status()
                hist = r.json()
                if prompt_id in hist:
                    entry = hist[prompt_id]
                    status = entry.get("status", {})
                    if status.get("status_str") == "error":
                        raise RuntimeError(f"ComfyUI error: {status.get('messages')}")
                    if status.get("completed", True):
                        return entry["outputs"]
                await asyncio.sleep(poll_s)
        raise TimeoutError(f"ComfyUI prompt {prompt_id} no terminó en {timeout_s}s")

    async def download(self, file_info: dict[str, str], dest_dir: Path) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        params = {"filename": file_info["filename"], "subfolder": file_info.get("subfolder", ""),
                  "type": file_info.get("type", "output")}
        async with self._client(600) as c:
            r = await c.get(f"{self.base}/view", params=params)
            r.raise_for_status()
            p = dest_dir / file_info["filename"]
            p.write_bytes(r.content)
            return p

    async def upload_input(self, local: Path) -> str:
        async with self._client(600) as c:
            r = await c.post(f"{self.base}/upload/image",
                             files={"image": (local.name, local.read_bytes())}, data={"overwrite": "true"})
            r.raise_for_status()
            return r.json()["name"]


def output_files(outputs: dict[str, Any]) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for node_out in outputs.values():
        for key in ("images", "gifs", "videos", "audio"):
            files.extend(node_out.get(key, []))
    return files
