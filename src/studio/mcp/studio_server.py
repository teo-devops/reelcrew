"""MCP 'cabina de dirección': controla la plataforma desde Claude Desktop / Claude Code.

Esta es la interfaz más intuitiva para el equipo creativo: hablar con Claude
("lanza la campaña del brief X", "¿qué está pendiente de aprobar?", "aprueba el color con esta nota")
mientras Temporal UI queda para operaciones y la web de revisión para ver los cortes.
"""

from __future__ import annotations

import os
from typing import Any

from mcp.server.mcpserver import MCPServer

from studio.models import AssetRef, Brief, VideoTopic
from studio.orchestrator.client import Studio
from studio.platforms import target_platforms

server = MCPServer("studio", instructions=(
    "Cabina de control de la plataforma de producción. Lanza campañas desde briefs, consulta su "
    "estado y resuelve las aprobaciones humanas (gates). Antes de aprobar, muestra al usuario qué "
    "está aprobando."))


async def _studio() -> Studio:
    return await Studio.create()


@server.tool()
async def list_campaigns() -> list[dict[str, Any]]:
    """Campañas recientes con etapa, gates pendientes y coste."""
    return await (await _studio()).list_campaigns()


@server.tool()
async def gate_detail(gate_id: str) -> dict[str, Any] | None:
    """Qué hay que revisar en un gate (plan, resultado de la tarea, criterios, historial) y dónde (web/Kitsu)."""
    return await (await _studio()).gate(gate_id)


@server.tool()
def list_platforms() -> list[str]:
    """Plataformas configuradas (claves válidas para Brief.platforms)."""
    return target_platforms()


@server.tool()
async def submit_brief(title: str, objective: str, platforms: list[str], audience: str = "",
                       tone: str = "", source_asset_paths: list[str] | None = None,
                       constraints: list[str] | None = None, require_human_gates: bool = True,
                       videos: list[dict] | None = None,
                       generation_providers: dict[str, str] | None = None,
                       language: str = "es", voice_id: str = "") -> dict:
    """Crea un brief y lanza la campaña. source_asset_paths: rutas bronze/... ya ingestadas.

    videos: una campaña puede tener varios vídeos, cada uno con su temática, p.ej.
    [{"title": "Ep. 1", "topic": "Cómo elegir zapatilla", "source_asset_paths": ["bronze/..."],
      "platforms": ["tiktok"], "language": "en", "voice_id": "john-uk",
      "treatments": {"edit": "new_edit", "captions": true, "motion": true, "voiceover": true,
                     "intensity": "medium"}}].
    treatments (qué hacer con el vídeo; lo marcado es obligatorio, lo demás lo decide la IA):
    edit auto | new_edit (montaje nuevo con cortes) | keep_edit (mantener el montaje subido y trabajar
    encima); captions, motion, voiceover, genai, images, grade_mix (bool); intensity light | medium | full.
    Sin videos, la campaña es un único vídeo con el objetivo como temática.
    language ("es" | "en") y voice_id son los de la campaña; cada vídeo puede fijar los suyos.
    """
    vids = [VideoTopic(title=v["title"], topic=v["topic"], notes=v.get("notes", ""),
                       platforms=v.get("platforms") or [], language=v.get("language") or None,
                       voice_id=v.get("voice_id", ""), treatments=v.get("treatments") or {},
                       source_assets=[AssetRef(layer="bronze", path=p)  # type: ignore[arg-type]
                                      for p in v.get("source_asset_paths", [])]) for v in (videos or [])]
    brief = Brief(title=title, objective=objective, platforms=platforms, audience=audience, tone=tone,
                  constraints=constraints or [], require_human_gates=require_human_gates, videos=vids,
                  generation_providers=generation_providers or {}, language=language,  # type: ignore[arg-type]
                  voice_id=voice_id,
                  source_assets=[AssetRef(layer="bronze", path=p) for p in (source_asset_paths or [])])  # type: ignore[arg-type]
    return {"campaign_id": await (await _studio()).submit(brief), "brief_id": brief.id}


@server.tool()
async def campaign_status(campaign_id: str) -> dict[str, Any]:
    """Estado completo: etapa, tareas por entregable, gates pendientes y coste acumulado."""
    return await (await _studio()).status(campaign_id)


@server.tool()
async def pending_approvals(campaign_id: str) -> list[str]:
    """Gates humanos pendientes (ids) de la campaña y de sus entregables."""
    return await (await _studio()).pending_gates(campaign_id)


@server.tool()
async def decide(gate_id: str, approved: bool, notes: str = "", action: str = "") -> str:
    """Aprueba o rechaza un gate. Si rechazas, 'notes' es el feedback que recibirá el agente.

    En un gate de fallo (kind task-failed) usa `action`: retry (reintentar), skip (seguir sin la tarea; solo
    si nada depende de ella) o abort (abandonar el entregable)."""
    from studio.orchestrator.client import GateError
    try:
        await (await _studio()).decide(gate_id, approved, notes, by=os.environ.get("USER", "human"), action=action)
    except GateError as e:
        return f"No se aplicó: {e}"
    return "ok"


@server.tool()
async def control_campaign(campaign_id: str, action: str, reason: str = "") -> str:
    """Pausa (pause), reanuda (resume) o cancela (cancel) una campaña en marcha y todos sus entregables.

    En pausa no se lanza trabajo nuevo (lo que corre termina). Cancelar es definitivo, exige motivo y no
    promueve nada a gold. Muestra a la persona qué vas a hacer antes de cancelar."""
    from studio.orchestrator.client import GateError
    if action not in ("pause", "resume", "cancel"):
        return "Acción desconocida: pause, resume o cancel"
    try:
        await (await _studio()).control(campaign_id, action, os.environ.get("USER", "human"), reason)
    except GateError as e:
        return f"No se aplicó: {e}"
    return "ok"


def main() -> None:
    server.run(os.environ.get("MCP_TRANSPORT", "stdio"))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
