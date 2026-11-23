"""Feed de actividad (studio.activity_feed) -> eventos del protocolo AG-UI.

Una campaña = un hilo (thread_id). Cada ejecución de un rol = un run (run_id) con su texto y sus
tool calls. Varios roles trabajan en paralelo, así que los runs se intercalan en el mismo stream;
cada evento lleva en `metadata` el rol, la tarea, el entregable y el vídeo para agruparlos en la web.
"""

from __future__ import annotations

from typing import Any

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    StateSnapshotEvent,
    TextMessageChunkEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

META_KEYS = ("role", "task_id", "deliverable_id", "video_id", "run_id")


def to_agui(ev: dict[str, Any]) -> list[BaseEvent]:
    """Traduce un evento del feed (puro, testeable)."""
    meta = {k: ev.get(k, "") for k in META_KEYS}
    run_id, thread_id = ev.get("run_id", ""), ev.get("campaign_id", "")
    t = ev.get("type")
    if t == "run_started":
        return [RunStartedEvent(thread_id=thread_id, run_id=run_id, metadata=meta)]
    if t == "text":
        return [TextMessageChunkEvent(message_id=f"{run_id}-{ev.get('ts', '')}", role="assistant",
                                      delta=ev.get("text", ""), metadata=meta)]
    if t == "tool_call":
        tcid = ev.get("tool_call_id", "")
        return [ToolCallStartEvent(tool_call_id=tcid, tool_call_name=ev.get("name", ""), metadata=meta),
                ToolCallArgsEvent(tool_call_id=tcid, delta=ev.get("args", ""), metadata=meta),
                ToolCallEndEvent(tool_call_id=tcid, metadata=meta)]
    if t == "tool_result":
        tcid = ev.get("tool_call_id", "")
        return [ToolCallResultEvent(message_id=f"{tcid}-result", tool_call_id=tcid, role="tool",
                                    content=ev.get("content", ""),
                                    metadata={**meta, "is_error": bool(ev.get("is_error"))})]
    if t == "run_finished":
        return [RunFinishedEvent(thread_id=thread_id, run_id=run_id,
                                 result={"cost_usd": ev.get("cost_usd", 0.0)}, metadata=meta)]
    if t == "run_error":
        return [RunErrorEvent(message=ev.get("message") or "El agente terminó con error", metadata=meta)]
    return []


def state_snapshot(status: dict[str, Any]) -> StateSnapshotEvent:
    """Estado de la campaña (etapa, tareas, gates) para refrescar la página sin recargar."""
    return StateSnapshotEvent(snapshot=status)


def gates_event(pending: list[str]) -> CustomEvent:
    return CustomEvent(name="studio.gates", value={"pending": pending})
