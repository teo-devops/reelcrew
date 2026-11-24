"""Feed de actividad (studio.activity_feed) -> eventos del protocolo AG-UI.

Una campaña = un hilo. Cada ejecución de un rol es un **subagente** de ese hilo (`SUBAGENT_*`, con
`subagent_run_id` = run_id y `name` = rol): varios roles trabajan en paralelo y sus eventos se intercalan
en el mismo stream, cada uno atribuido a su subagente. Además:

- `ACTIVITY_SNAPSHOT` (`studio.agent`) dice qué está haciendo cada rol (lo que pinta la oficina de Agentes);
- `REASONING_*` lleva el razonamiento del agente cuando lo hay;
- el estado de la campaña viaja como `STATE_SNAPSHOT` al conectar y `STATE_DELTA` (JSON Patch) después;
- los cambios de etapa son `STEP_STARTED/FINISHED`;
- los gates pendientes van en el estado como `interrupts` (y en el evento `studio.gates`).

Cada evento conserva en `metadata` el rol, la tarea, el entregable y el vídeo (compatibilidad).
"""

from __future__ import annotations

from typing import Any

from ag_ui.core import (
    ActivitySnapshotEvent,
    BaseEvent,
    CustomEvent,
    ReasoningMessageChunkEvent,
    StateDeltaEvent,
    StateSnapshotEvent,
    StepFinishedEvent,
    StepStartedEvent,
    SubagentErrorEvent,
    SubagentFinishedEvent,
    SubagentStartedEvent,
    TextMessageChunkEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

META_KEYS = ("role", "task_id", "deliverable_id", "video_id", "run_id", "campaign_id")
AGENT_ACTIVITY = "studio.agent"

# Qué hace un agente según la herramienta que usa (lo que anima la oficina). El resto = "typing".
READING_TOOLS = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "Skill"}
READING_MCP = {"list_assets", "read_json", "presigned_url", "download_to_local", "check_against_platform",
               "validate_timeline", "get_job_details", "list_capabilities", "list_generation_templates",
               "list_overlay_templates", "brand_kits", "voice_library", "list_platforms", "campaign_status"}
WAITING_GPU_MCP = {"get_job"}


def agent_state(event_type: str, tool: str = "") -> str:
    """idle | working | typing | reading | waiting_gpu | error (puro, testeable)."""
    if event_type == "run_started":
        return "working"
    if event_type == "run_finished":
        return "idle"
    if event_type == "run_error":
        return "error"
    if event_type == "tool_call":
        short = tool.rsplit("__", 1)[-1]
        if short in WAITING_GPU_MCP:
            return "waiting_gpu"
        if tool in READING_TOOLS or short in READING_MCP:
            return "reading"
    return "typing"


def _activity(ev: dict[str, Any], meta: dict[str, Any], state: str) -> ActivitySnapshotEvent:
    role = ev.get("role", "")
    return ActivitySnapshotEvent(
        message_id=f"agent:{role}", activity_type=AGENT_ACTIVITY, replace=True,
        subagent_run_id=ev.get("run_id") or None, metadata=meta,
        content={"role": role, "state": state, "tool": ev.get("name", ""), "task_id": ev.get("task_id", ""),
                 "campaign_id": ev.get("campaign_id", ""), "deliverable_id": ev.get("deliverable_id", ""),
                 "video_id": ev.get("video_id", ""), "run_id": ev.get("run_id", ""), "ts": ev.get("ts")})


def to_agui(ev: dict[str, Any]) -> list[BaseEvent]:
    """Traduce un evento del feed (puro, testeable)."""
    meta = {k: ev.get(k, "") for k in META_KEYS}
    run_id = ev.get("run_id", "")
    sub = run_id or None
    t = ev.get("type")
    if t == "run_started":
        return [SubagentStartedEvent(subagent_run_id=run_id, name=ev.get("role", ""),
                                     description=ev.get("task_id") or None, metadata=meta),
                _activity(ev, meta, agent_state(t))]
    if t == "text":
        return [TextMessageChunkEvent(message_id=f"{run_id}-{ev.get('ts', '')}", role="assistant",
                                      delta=ev.get("text", ""), subagent_run_id=sub, metadata=meta)]
    if t == "reasoning":
        return [ReasoningMessageChunkEvent(message_id=f"{run_id}-r-{ev.get('ts', '')}", delta=ev.get("text", ""),
                                           subagent_run_id=sub, metadata=meta)]
    if t == "tool_call":
        tcid = ev.get("tool_call_id", "")
        return [ToolCallStartEvent(tool_call_id=tcid, tool_call_name=ev.get("name", ""), subagent_run_id=sub,
                                   metadata=meta),
                ToolCallArgsEvent(tool_call_id=tcid, delta=ev.get("args", ""), subagent_run_id=sub, metadata=meta),
                ToolCallEndEvent(tool_call_id=tcid, subagent_run_id=sub, metadata=meta),
                _activity(ev, meta, agent_state(t, ev.get("name", "")))]
    if t == "tool_result":
        tcid = ev.get("tool_call_id", "")
        return [ToolCallResultEvent(message_id=f"{tcid}-result", tool_call_id=tcid, role="tool",
                                    content=ev.get("content", ""), subagent_run_id=sub,
                                    metadata={**meta, "is_error": bool(ev.get("is_error"))})]
    if t == "run_finished":
        return [SubagentFinishedEvent(subagent_run_id=run_id, result={"cost_usd": ev.get("cost_usd", 0.0)},
                                      metadata=meta),
                _activity(ev, meta, agent_state(t))]
    if t == "run_error":
        return [SubagentErrorEvent(subagent_run_id=run_id, message=ev.get("message") or "El agente terminó con error",
                                   metadata=meta),
                _activity(ev, meta, agent_state(t))]
    return []


def with_interrupts(status: dict[str, Any], pending: list[str]) -> dict[str, Any]:
    """El estado con los gates pendientes como interrupts de AG-UI (id = gate)."""
    return {**status, "interrupts": [{"id": g, "reason": g.split(":")[-2] if g.count(":") >= 2 else "gate"}
                                     for g in pending]}


def state_snapshot(status: dict[str, Any]) -> StateSnapshotEvent:
    """Estado completo de la campaña (al conectar y cada cierto tiempo, como línea base de los deltas)."""
    return StateSnapshotEvent(snapshot=status)


def _pointer(key: str) -> str:
    return "/" + key.replace("~", "~0").replace("/", "~1")


def state_delta(before: dict[str, Any], after: dict[str, Any]) -> StateDeltaEvent | None:
    """JSON Patch (RFC 6902) de primer nivel entre dos estados. None si no cambió nada."""
    ops: list[dict[str, Any]] = []
    for k, v in after.items():
        if k not in before:
            ops.append({"op": "add", "path": _pointer(k), "value": v})
        elif before[k] != v:
            ops.append({"op": "replace", "path": _pointer(k), "value": v})
    ops += [{"op": "remove", "path": _pointer(k)} for k in before if k not in after]
    return StateDeltaEvent(delta=ops) if ops else None


def step_events(before: str | None, after: str) -> list[BaseEvent]:
    """STEP_FINISHED de la etapa anterior y STEP_STARTED de la nueva."""
    if before == after:
        return []
    out: list[BaseEvent] = []
    if before:
        out.append(StepFinishedEvent(step_name=before))
    out.append(StepStartedEvent(step_name=after))
    return out


def gates_event(pending: list[str]) -> CustomEvent:
    return CustomEvent(name="studio.gates", value={"pending": pending})
