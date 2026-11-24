"""MCP `studio-ops`: los sentidos de la IA que opera la plataforma (no la que produce contenido).

Complementa a `studio` (campañas y gates), `capabilities` (jobs) y `medallion` (lago): este responde
«¿está sana la instalación?, ¿qué está atascado y por qué?, ¿qué desplegaría este overlay?».
Todo es de SOLO LECTURA: ninguna tool aplica, reinicia ni borra nada. Las acciones las decide y
ejecuta una persona (las skills `ops-operar` y `ops-desplegar` dicen cuáles proponer).
"""

from __future__ import annotations

import os
from typing import Any

from mcp.server.mcpserver import MCPServer

from studio.ops import k8s

server = MCPServer(
    "studio-ops",
    instructions=(
        "Diagnóstico de la plataforma studio-agents, solo lectura. Empieza siempre por `doctor`; sigue con "
        "`stuck` o `explain_workflow` si hay trabajo que no avanza, y con `k8s_pods`/`k8s_logs`/`k8s_events` "
        "si está en Kubernetes. Cita lo medido (check id, cola, workflow id) y propone el arreglo a la persona: "
        "este servidor no cambia nada. Sigue la skill `ops-operar` para el árbol de diagnóstico."
    ),
)


@server.tool()
async def doctor(areas: list[str] | None = None, include_ok: bool = False, source: str = "auto") -> dict[str, Any]:
    """Salud de la instalación: config, LLM, Temporal, colas con worker, almacenamiento, base de datos,
    trazas y proveedores. areas: limita a [config, llm, temporal, storage, database, observability,
    workers, providers]. Por defecto solo devuelve avisos y fallos (include_ok=True para todo).
    source: auto (la API del despliegue si responde; si no, este proceso) | api | local.
    Mira `source` en la respuesta: un informe «local» describe el portátil, no los pods."""
    from studio.ops.checks import diagnose

    r, origin = await diagnose(source, set(areas) if areas else None)  # type: ignore[arg-type]
    checks = r.checks if include_ok else r.failing()
    return {
        "source": origin,
        "status": r.status,
        "counts": r.counts,
        "at": r.at,
        "checks": [c.model_dump() for c in checks],
    }


@server.tool()
async def queues() -> list[dict[str, Any]]:
    """Cada cola de Temporal que usa esta instalación: quién la necesita, si es imprescindible,
    qué workers escuchan y cuánto trabajo espera."""
    from studio.ops.temporal import client_or_none, queue_checks

    client, err = await client_or_none()
    if client is None:
        return [{"error": f"Temporal no responde: {err}"}]
    return [{"status": c.status, "summary": c.summary, "hint": c.hint, **c.detail} for c in await queue_checks(client)]


@server.tool()
async def stuck(older_than_s: int = 900) -> list[dict[str, Any]]:
    """Workflows en marcha que no avanzan: activities que nadie toma (falta worker) o que reintentan en
    bucle, y jobs de capacidades que llevan más de older_than_s en marcha."""
    from studio.ops.temporal import client_or_none
    from studio.ops.temporal import stuck as _stuck

    client, err = await client_or_none()
    if client is None:
        return [{"error": f"Temporal no responde: {err}"}]
    return await _stuck(client, older_than_s)


@server.tool()
async def explain_workflow(workflow_id: str) -> dict[str, Any]:
    """Estado de una campaña, entregable o job (cmp-…, cmp-…--v1--d1, job-…): lo pendiente, el
    diagnóstico y los últimos fallos de su historial con su mensaje."""
    from studio.ops.temporal import client_or_none, explain

    client, err = await client_or_none()
    if client is None:
        return {"error": f"Temporal no responde: {err}"}
    return await explain(client, workflow_id)


@server.tool()
def settings_summary() -> dict[str, Any]:
    """Configuración efectiva SIN secretos: endpoints, colas, proveedor de LLM y modelos, indicadores."""
    from studio.config import get_settings

    s = get_settings()
    secret = ("key", "secret", "password", "token", "api_key")
    return {
        k: v for k, v in s.model_dump(mode="json").items() if not any(w in k for w in secret) and k != "database_url"
    } | {"database_url": s.database_url.split("@")[-1]}


@server.tool()
def k8s_overlays() -> dict[str, Any]:
    """Overlays de despliegue (dev, cloud, onprem, hybrid, prod), sus componentes e imágenes, y el
    contexto de kubectl activo con si el clúster responde."""
    return {"overlays": k8s.overlays(), "kubectl": k8s.context()}


@server.tool()
def k8s_render(overlay: str) -> dict[str, Any]:
    """Recursos que crearía `kubectl apply -k infra/k8s/overlays/<overlay>`, sin aplicar nada."""
    return k8s.render(overlay)


@server.tool()
def k8s_pods(namespace: str = k8s.NAMESPACE) -> dict[str, Any]:
    """Pods del namespace con fase, listos, reinicios y motivo si no están sanos (CrashLoopBackOff…)."""
    return k8s.pods(namespace)


@server.tool()
def k8s_logs(pod: str, tail: int = 200, previous: bool = False, namespace: str = k8s.NAMESPACE) -> dict[str, Any]:
    """Últimas líneas del log de un pod. previous=True: el del contenedor anterior (tras un reinicio)."""
    return k8s.logs(pod, namespace, tail, previous)


@server.tool()
def k8s_events(namespace: str = k8s.NAMESPACE) -> dict[str, Any]:
    """Eventos no normales recientes del namespace (ImagePullBackOff, FailedScheduling, OOMKilled…)."""
    return k8s.events(namespace)


def main() -> None:
    server.run(os.environ.get("MCP_TRANSPORT", "stdio"))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
