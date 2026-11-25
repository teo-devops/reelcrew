"""Ejecución de un rol con el Claude Agent SDK.

Cada invocación es UNA tarea acotada: objetivo + contexto + criterios de aceptación + esquema de salida.
El agente tiene sus skills (.claude/skills), sus MCP (config/routing.yaml) y un presupuesto.
La durabilidad (reintentos, reanudación, aprobaciones) NO es cosa del agente: la pone Temporal.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shlex
from typing import Any, TypeVar

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from pydantic import BaseModel

from studio import llm, telemetry
from studio.activity_feed import Feed, FeedContext
from studio.agents.registry import RoleDef, get_role
from studio.config import get_settings
from studio.platforms import routing

T = TypeVar("T", bound=BaseModel)

HEARTBEAT_EVERY_S = 30.0


class _Progress:
    """Lo que el heartbeat cuenta a Temporal mientras el agente trabaja (y lo que se ve en su UI)."""

    def __init__(self, run_id: str) -> None:
        self.run_id, self.messages, self.last = run_id, 0, ""

    def details(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "messages": self.messages, "last": self.last}


async def _heartbeat(progress: _Progress, every_s: float) -> None:
    """Latido de la activity mientras corre el agente.

    Sin él, una tarea que dura más que `heartbeat_timeout` se da por perdida y Temporal la reintenta
    mientras el intento original sigue vivo (dos agentes escribiendo lo mismo). El latido además es el
    canal por el que llega la cancelación: sin latidos, el agente no se entera de que debe parar.
    """
    from temporalio import activity

    while True:
        activity.heartbeat(progress.details())
        await asyncio.sleep(every_s)


def _in_activity() -> bool:
    from temporalio import activity

    return activity.in_activity()

HOUSE_RULES = """
## Reglas de la casa (aplican a todos los roles)
- Trabajas dentro de una plataforma orquestada: haz SOLO tu tarea y devuelve el resultado estructurado.
- Nunca modifiques bronze. Lee de bronze/silver, escribe en silver (borradores) en la rama de la campaña.
- Usa las herramientas MCP `medallion` para leer/escribir assets; nunca rutas locales inventadas.
- Pide CAPACIDADES (MCP `capabilities`), no herramientas: generar, previsualizar, conformar, renderizar.
  Son jobs durables: si una tool devuelve un job id sin resultado, consulta con `get_job`; nunca lo relances.
- Si falta información crítica, no inventes: marca la tarea como bloqueada en `summary` explicando qué falta.
- Antes de dar algo por terminado, comprueba cada criterio de aceptación y dilo explícitamente.
"""


def _mcp_for(role: str) -> dict[str, Any]:
    cfg = routing()
    servers: dict[str, Any] = {}
    for name in cfg["roles"][role].get("mcp", []):
        spec = dict(cfg["mcp_servers"][name])
        if spec.get("type") == "stdio":
            if "${" in str(spec.get("command", "")):
                continue  # herramienta no configurada en esta máquina (p.ej. NLE fuera de la workstation)
            args = [a for a in spec.get("args", []) if a and "${" not in str(a)]
            # args puede venir como un único string expandido desde env
            flat: list[str] = []
            for a in args:
                flat.extend(shlex.split(str(a)))
            env = {"STUDIO_AGENT_ROLE": role, **{k: v for k, v in os.environ.items() if k.startswith("STUDIO_")}}
            servers[name] = {"type": "stdio", "command": spec["command"], "args": flat, "env": env}
        else:
            servers[name] = spec
    return servers


def _model_for(role: RoleDef) -> str:
    s = get_settings()
    alias = routing()["roles"][role.name].get("model", "default")
    return s.planning_model if alias == "planning" else s.default_model


def build_options(role: RoleDef, output_schema: dict[str, Any] | None,
                  trace_attrs: dict[str, str] | None = None) -> ClaudeAgentOptions:
    s = get_settings()
    mcp = _mcp_for(role.name)
    allowed = list(role.tools) + ["Skill"] + [f"mcp__{name}" for name in mcp]
    opts = ClaudeAgentOptions(
        system_prompt=f"{role.prompt}\n{HOUSE_RULES}",
        model=_model_for(role),
        cwd=str(s.repo_root),
        setting_sources=["project"],        # carga .claude/skills y CLAUDE.md del repo
        skills=role.skills or None,
        allowed_tools=allowed,
        permission_mode="dontAsk",          # headless: lo que no está permitido se deniega
        mcp_servers=mcp,
        max_turns=s.max_turns_per_task,
        max_budget_usd=s.max_budget_usd_per_task,
        # Un mensaje del CLI puede llevar imágenes en base64 (hojas de contacto, fotogramas): el tope por
        # defecto del SDK (1 MB) tumbaba la tarea entera con CLIJSONDecodeError.
        max_buffer_size=32 * 1024 * 1024,
        # Telemetría del CLI: hereda la traza de la activity (TRACEPARENT) y la etiqueta con campaña/rol.
        # Plataforma de Claude (Anthropic / Bedrock / Vertex) + telemetría etiquetada con campaña y rol.
        env={**llm.llm_env(), **telemetry.agent_env({"studio.role": role.name, **(trace_attrs or {})})},
    )
    if output_schema:
        opts.output_format = {"type": "json_schema", "schema": output_schema}
    return opts


async def run_role(role_name: str, task_prompt: str, output_model: type[T] | None = None,
                   feed: FeedContext | None = None, resume: str | None = None) -> tuple[T | str, ResultMessage]:
    """Ejecuta un rol y devuelve (salida_tipada_o_texto, ResultMessage con coste/sesión).

    `feed` identifica la tarea (campaña, entregable, tarea): con él la ejecución se etiqueta en la traza
    y su actividad se publica en vivo para la web de revisión. `resume` = session_id de un intento anterior:
    se continúa esa conversación (en una rama nueva, fork) en vez de empezar de cero.
    """
    from opentelemetry import trace

    role = get_role(role_name)
    schema = output_model.model_json_schema() if output_model else None
    attrs = {"studio.campaign_id": feed.campaign_id, "studio.video_id": feed.video_id,
             "studio.deliverable_id": feed.deliverable_id, "studio.task_id": feed.task_id} if feed else {}
    attrs = {k: v for k, v in attrs.items() if v}
    live = Feed(feed) if feed else None
    progress = _Progress(feed.run_id if feed else "")
    beat = asyncio.create_task(_heartbeat(progress, HEARTBEAT_EVERY_S)) if _in_activity() else None
    result: ResultMessage | None = None
    tracer = trace.get_tracer("studio.agents")
    with tracer.start_as_current_span(f"agent {role_name}", attributes={"studio.role": role_name, **attrs}) as span:
        try:
            if live:
                live.started()
            # El SDK inyecta TRACEPARENT del span activo en el CLI: sus spans cuelgan de este.
            # aclosing: si Temporal cancela (CancelledError), el generador se cierra y el CLI del agente
            # termina en vez de quedar huérfano.
            options = build_options(role, schema, attrs)
            if resume and options is not None:
                options.resume, options.fork_session = resume, True
            async with contextlib.aclosing(query(prompt=task_prompt, options=options)) as stream:
                async for msg in stream:
                    progress.messages += 1
                    progress.last = type(msg).__name__
                    if live:
                        live.message(msg)
                    if isinstance(msg, ResultMessage):
                        result = msg
            if result is not None:
                span.set_attribute("studio.cost_usd", result.total_cost_usd or 0.0)
                span.set_attribute("studio.num_turns", result.num_turns)
        except asyncio.CancelledError:
            if live:
                live.cancelled()
            raise
        finally:
            if beat:
                beat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await beat
            if live:
                live.close()
    if result is None:
        raise RuntimeError(f"{role_name}: el agente terminó sin ResultMessage")
    if result.is_error:
        raise RuntimeError(f"{role_name}: error del agente ({result.subtype}): {result.errors or result.result}")
    if output_model is None:
        return (result.result or ""), result
    payload = result.structured_output
    if payload is None:  # fallback defensivo: JSON en el texto final
        payload = json.loads((result.result or "").strip().removeprefix("```json").removesuffix("```"))
    return output_model.model_validate(payload), result
