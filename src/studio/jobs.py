"""Lanzar un job de capacidad: una sola puerta para el MCP `capabilities`, la API y el Playground.

El que llama dice QUÉ (capacidad + params); `config/capabilities.yaml` decide QUIÉN y DÓNDE
(CapabilityJobWorkflow → route_capability). Este módulo solo arma el CapabilityJob y lo encola.
"""

from __future__ import annotations

from typing import Any

from studio.models import CapabilityJob


async def campaign_providers(studio: Any, campaign_id: str) -> dict[str, str]:
    """Preferencias de proveedor de la campaña (Brief.generation_providers); {} si no se puede leer."""
    if not campaign_id:
        return {}
    try:
        return (await studio.status(campaign_id)).get("generation_providers") or {}
    except Exception:  # noqa: BLE001 - sin campaña consultable se usan rol/plantilla/defecto
        return {}


async def submit_capability(studio: Any, capability: str, params: dict[str, Any], *, branch: str,
                            project: str = "", campaign_id: str = "", provider: str | None = None,
                            requested_by: str = "human") -> str:
    """Encola el job y devuelve su workflow id (`job-…`). No espera: consulta con `studio.get_job`."""
    job = CapabilityJob(capability=capability, provider=provider, params=params, branch=branch,
                        project=project, campaign_id=campaign_id, requested_by=requested_by,
                        campaign_providers=await campaign_providers(studio, campaign_id))
    return await studio.submit_job(job)


async def run_capability(studio: Any, capability: str, params: dict[str, Any], *, branch: str,
                         project: str = "", campaign_id: str = "", provider: str | None = None,
                         requested_by: str = "human", wait_s: float = 120) -> dict:
    """Encola y espera hasta wait_s: el resultado si terminó, o el estado y el job id si sigue."""
    wid = await submit_capability(studio, capability, params, branch=branch, project=project,
                                  campaign_id=campaign_id, provider=provider, requested_by=requested_by)
    return await studio.get_job(wid, wait_s)
