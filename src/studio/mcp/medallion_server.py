"""MCP del lago de media (medallón). Aplica la política de escritura por rol (layers.WRITE_POLICY)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from studio.medallion import can_write
from studio.medallion.layers import layer_of
from studio.medallion.store import MediaStore
from studio.platforms import platform_spec

ROLE = os.environ.get("STUDIO_AGENT_ROLE", "human")
server = MCPServer("medallion", instructions=(
    "Acceso al lago de media por capas: bronze (raw inmutable), silver (trabajo/enriquecido), "
    "gold (aprobado). Lee libremente; escribe solo donde tu rol lo permite y siempre en la rama "
    "de la campaña."))


@server.tool()
def list_assets(prefix: str, branch: str = "main") -> list[str]:
    """Lista objetos bajo un prefijo (p.ej. 'silver/mi-proyecto/')."""
    return MediaStore().list(prefix, branch)


@server.tool()
def read_json(path: str, branch: str = "main") -> Any:
    """Lee un JSON (probe, transcript, scenes, manifest...)."""
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        from studio.models import AssetRef
        p = store.get_file(AssetRef(layer=layer_of(path), path=path, branch=branch), Path(tmp) / "f.json")
        return json.loads(p.read_text(encoding="utf-8"))


@server.tool()
def write_json(path: str, data: Any, branch: str) -> dict:
    """Escribe un JSON (EDL, notas de color, copy, etc.) en la rama de campaña."""
    if not can_write(ROLE, path):
        raise PermissionError(f"Rol '{ROLE}' no puede escribir en {layer_of(path)} ({path})")
    try:
        return MediaStore().put_json(data, path, branch).model_dump(mode="json")
    except Exception as e:  # noqa: BLE001 - el agente necesita el motivo, no "Error executing tool"
        raise RuntimeError(f"No se pudo escribir {path} en {branch}: {type(e).__name__}: {e}") from e


@server.tool()
def upload_local_file(local_path: str, path: str, branch: str, kind: str = "video") -> dict:
    """Sube un fichero local (p.ej. un render de Resolve) a la rama de campaña."""
    if not can_write(ROLE, path):
        raise PermissionError(f"Rol '{ROLE}' no puede escribir en {layer_of(path)} ({path})")
    try:
        return MediaStore().put_file(Path(local_path), path, branch, kind).model_dump(mode="json")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"No se pudo subir {local_path} a {path} en {branch}: {type(e).__name__}: {e}") from e


@server.tool()
def download_to_local(path: str, branch: str = "main", dest_dir: str = "") -> str:
    """Descarga un asset a disco local y devuelve su ruta (p.ej. para medirlo con check_against_platform
    o importarlo en el Media Pool de Resolve). Sin dest_dir, va a una carpeta temporal."""
    from studio.models import AssetRef
    ref = AssetRef(layer=layer_of(path), path=path, branch=branch)
    dest = Path(dest_dir) if dest_dir else Path(tempfile.mkdtemp(prefix="medallion-"))
    return str(MediaStore().get_file(ref, dest / Path(path).name))


@server.tool()
def presigned_url(path: str, branch: str = "main", expires_s: int = 3600) -> str:
    """URL temporal para revisión humana o para herramientas externas."""
    from studio.models import AssetRef
    return MediaStore().presigned_url(AssetRef(layer=layer_of(path), path=path, branch=branch), expires_s)


@server.tool()
def check_against_platform(local_path: str, platform: str, base_path: str = "") -> dict:
    """Mide un master local contra la spec de la plataforma: resolución, fps, códec, bitrate, duración,
    loudness, true peak y tramos en negro. base_path (local): la base de un overlay_on_base; sus negros
    no cuentan. `problems` vacío = cumple (la misma medida que el QA determinista)."""
    from studio.gfx.composite import measure
    from studio.platforms import spec_check

    spec = platform_spec(platform)
    m = measure(Path(local_path), blacks=True, base=Path(base_path) if base_path else None)
    checks = spec_check(m, spec)
    return {"spec": spec, "measured": m, "passed": not any(checks.values()),
            "problems": {k: v for k, v in checks.items() if v}}


@server.tool()
def validate_timeline(path: str, branch: str) -> dict:
    """Valida un timeline OTIO de silver y devuelve su resumen (duración, clips, in/out, marcadores)."""
    from studio.timeline.otio_tools import loads, summarize
    try:
        data = read_json(path, branch)
        return {"valid": True, **summarize(loads(json.dumps(data)))}
    except Exception as e:  # noqa: BLE001 - el agente necesita el motivo, no "Error executing tool"
        return {"valid": False, "error": f"{type(e).__name__}: {e}"}


@server.tool()
def commit(branch: str, message: str) -> str:
    """Commit atómico de los cambios de la rama (trazabilidad tipo git de toda la media)."""
    return MediaStore().commit(branch, f"[{ROLE}] {message}", {"role": ROLE})


def main() -> None:
    server.run(os.environ.get("MCP_TRANSPORT", "stdio"))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
