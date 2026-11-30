"""Lo que Temporal sabe de la plataforma: colas con o sin worker, workflows atascados y por qué falló uno."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from temporalio.api.enums.v1 import EventType, PendingActivityState, TaskQueueType
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest
from temporalio.client import Client, WorkflowExecutionStatus

from studio.config import get_settings
from studio.ops.checks import TIMEOUT_S, Check, Status

STUCK_SCHEDULED_S = 300  # una activity sin empezar 5 min = nadie escucha su cola
STUCK_ATTEMPTS = 3  # más reintentos que esto = algo falla de forma repetida
LIST_LIMIT = 100


async def client_or_none() -> tuple[Client | None, str]:
    from studio.orchestrator.worker import connect

    try:
        return await asyncio.wait_for(connect(), timeout=TIMEOUT_S), ""
    except Exception as e:  # noqa: BLE001
        return None, str(e) or type(e).__name__


def expected_queues() -> dict[str, dict[str, Any]]:
    """Colas que esta instalación usa: quién las necesita y si son imprescindibles.

    Imprescindibles: la de workflows, la de cada rol y la del proveedor por defecto de cada capacidad.
    Opcionales: las de otros proveedores configurados (se usan si alguien los elige o como desborde).
    """
    from studio.platforms import capabilities, provider_available, queue_for_role, routing

    s = get_settings()
    q: dict[str, dict[str, Any]] = {}

    def add(name: str, who: str, required: bool) -> None:
        e = q.setdefault(name, {"needed_by": [], "required": False})
        e["needed_by"].append(who)
        e["required"] = e["required"] or required

    add(s.queue_agents, "workflows de campaña y jobs", True)
    for role in routing().get("roles") or {}:
        add(queue_for_role(role), f"rol {role}", True)   # con Resolve deshabilitado, su cola de respaldo
    for cap, c in capabilities().items():
        for p, spec in c.get("providers", {}).items():
            if provider_available(spec):
                add(spec["queue"], f"{cap} · {p}", p == c.get("default_provider"))
    if s.resolve_session_enabled:   # ADR-0010: sin worker, cada sesión espera 30 min y sigue con el master ffmpeg
        add(s.queue_resolve_jobs, "sesión interactiva en Resolve", False)
    return q


async def describe_queue(client: Client, name: str) -> dict[str, Any]:
    """Workers escuchando (workflow y activity) y trabajo en espera, si el servidor lo informa."""
    s = get_settings()
    out: dict[str, Any] = {"queue": name}
    for kind, tq_type in (
        ("workflow", TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW),
        ("activity", TaskQueueType.TASK_QUEUE_TYPE_ACTIVITY),
    ):
        req = DescribeTaskQueueRequest(
            namespace=s.temporal_namespace, task_queue=TaskQueue(name=name), task_queue_type=tq_type, report_stats=True
        )
        try:
            res = await client.workflow_service.describe_task_queue(req, timeout=timedelta(seconds=TIMEOUT_S))
        except Exception as e:  # noqa: BLE001
            out[kind] = {"error": str(e)}
            continue
        pollers = [
            {
                "identity": p.identity,
                "last_access": p.last_access_time.ToDatetime(UTC).isoformat()
                if p.HasField("last_access_time")
                else None,
            }
            for p in res.pollers
        ]
        info: dict[str, Any] = {"pollers": pollers}
        if res.HasField("stats"):
            info["backlog"] = res.stats.approximate_backlog_count
            info["backlog_age_s"] = res.stats.approximate_backlog_age.seconds
        out[kind] = info
    return out


def queue_status(
    name: str, meta: dict[str, Any], pollers: int, backlog: int, backlog_age_s: int
) -> tuple[Status, str, str]:
    """Gravedad de una cola: `fail` solo cuando bloquea producción AHORA.

    - fail: cola del núcleo (workflows y agentes en el clúster) sin worker, o trabajo esperando sin nadie.
    - warn: capacidad no disponible sin trabajo pendiente (p.ej. sin GPU o sin workstation conectada:
      la producción avanza hasta que un job la necesite), o worker que no da abasto.
    """
    s = get_settings()
    who = ", ".join(meta["needed_by"])
    if pollers:
        if backlog and backlog_age_s > STUCK_SCHEDULED_S:
            return (
                "warn",
                f"{name}: {backlog} tareas esperando a un worker ocupado",
                "Hay worker pero no da abasto: escala la cola (KEDA) o revisa la máquina",
            )
        return "ok", f"{name}: {pollers} worker(s) escuchando", ""
    start = f"Arranca un worker de la cola {name} (skill ops-operar · tabla de workers)"
    if name in (s.queue_agents, s.queue_media):
        return "fail", f"{name}: ningún worker escuchando (núcleo: nada avanza)", start
    if backlog:
        return "fail", f"{name}: {backlog} tareas esperando y ningún worker", f"{start}. Bloqueado: {who}"
    if meta["required"]:
        return (
            "warn",
            f"{name}: sin worker · no disponible: {who}",
            f"Nada espera ahora; cuando un job lo necesite se quedará en cola. {start}",
        )
    return "warn", f"{name}: sin worker (opcional)", f"Solo hace falta si se elige {who}"


POLLER_LIVE_S = 90  # Temporal recuerda unos minutos a workers ya muertos; uno vivo vuelve a sondear en <= 60 s


def live_workers(d: dict[str, Any], now: datetime | None = None) -> int:
    """Workers distintos vistos hace poco (un mismo proceso sondea workflows y activities)."""
    now = now or datetime.now(UTC)
    seen: set[str] = set()
    for k in ("workflow", "activity"):
        for p in (d.get(k) or {}).get("pollers", []):
            last = p.get("last_access")
            if last is None or (now - datetime.fromisoformat(last)).total_seconds() <= POLLER_LIVE_S:
                seen.add(p["identity"])
    return len(seen)


async def queue_checks(client: Client) -> list[Check]:
    expected = expected_queues()
    described = await asyncio.gather(*(describe_queue(client, q) for q in expected))
    out: list[Check] = []
    for d in described:
        name = d["queue"]
        meta = expected[name]
        # Un worker escucha workflows y activities a la vez: se cuentan procesos distintos, no sondeos
        pollers = live_workers(d)
        backlog = sum((d.get(k) or {}).get("backlog", 0) for k in ("workflow", "activity"))
        age = max((d.get(k) or {}).get("backlog_age_s", 0) for k in ("workflow", "activity"))
        status, summary, hint = queue_status(name, meta, pollers, backlog, age)
        out.append(
            Check(
                id=f"workers.{name}",
                area="workers",
                status=status,
                summary=summary,
                detail={**d, "needed_by": meta["needed_by"], "required": meta["required"], "backlog": backlog,
                        "live_workers": pollers},
                hint=hint,
            )
        )
    return out


# ------------------------------------------------------------------ workflows
def _ts(t: Any) -> str | None:
    return t.ToDatetime(UTC).isoformat() if t is not None and t.seconds else None


def _pending(desc_raw: Any) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    out = []
    for a in desc_raw.pending_activities:
        scheduled = a.scheduled_time.ToDatetime(UTC) if a.scheduled_time.seconds else None
        out.append(
            {
                "activity": a.activity_type.name,
                "state": PendingActivityState.Name(a.state).removeprefix("PENDING_ACTIVITY_STATE_"),
                "attempt": a.attempt,
                "max_attempts": a.maximum_attempts,
                "waiting_s": int((now - scheduled).total_seconds()) if scheduled else None,
                "last_failure": a.last_failure.message if a.HasField("last_failure") else "",
                "last_worker": a.last_worker_identity,
            }
        )
    return out


def _diagnose(p: dict[str, Any]) -> str:
    if p["state"] == "SCHEDULED" and (p["waiting_s"] or 0) > STUCK_SCHEDULED_S and p["attempt"] <= 1:
        return "nadie ha tomado esta activity: falta un worker en su cola"
    if p["attempt"] > STUCK_ATTEMPTS:
        return f"falla de forma repetida ({p['attempt']} intentos): {p['last_failure'][:300]}"
    return ""


async def stuck(client: Client, older_than_s: int = 900) -> list[dict[str, Any]]:
    """Workflows en marcha con algo que no avanza: activities sin worker o reintentando en bucle."""
    rows: list[dict[str, Any]] = []
    now = datetime.now(UTC)
    async for wf in client.list_workflows('ExecutionStatus="Running"', limit=LIST_LIMIT):
        age = (now - wf.start_time).total_seconds() if wf.start_time else 0
        try:
            desc = await client.get_workflow_handle(wf.id, run_id=wf.run_id).describe()
        except Exception:  # noqa: BLE001
            continue
        pend = _pending(desc.raw_description)
        reasons = [r for r in (_diagnose(p) for p in pend) if r]
        if reasons or (age > older_than_s and wf.workflow_type == "CapabilityJobWorkflow"):
            rows.append(
                {
                    "workflow_id": wf.id,
                    "type": wf.workflow_type,
                    "running_s": int(age),
                    "pending_activities": pend,
                    "reasons": reasons or [f"job en marcha desde hace {int(age // 60)} min"],
                }
            )
    return rows


async def explain(client: Client, workflow_id: str) -> dict[str, Any]:
    """Estado de un workflow, lo que tiene pendiente y los últimos fallos de su historial."""
    h = client.get_workflow_handle(workflow_id)
    desc = await h.describe()
    status = WorkflowExecutionStatus(desc.status).name if desc.status else "UNKNOWN"
    failures: list[dict[str, Any]] = []
    fail_types = {
        EventType.EVENT_TYPE_ACTIVITY_TASK_FAILED: "activity_task_failed_event_attributes",
        EventType.EVENT_TYPE_ACTIVITY_TASK_TIMED_OUT: "activity_task_timed_out_event_attributes",
        EventType.EVENT_TYPE_WORKFLOW_EXECUTION_FAILED: "workflow_execution_failed_event_attributes",
        EventType.EVENT_TYPE_WORKFLOW_TASK_FAILED: "workflow_task_failed_event_attributes",
        EventType.EVENT_TYPE_CHILD_WORKFLOW_EXECUTION_FAILED: "child_workflow_execution_failed_event_attributes",
    }
    scheduled: dict[int, dict[str, str]] = {}  # event_id de ActivityTaskScheduled -> qué activity y en qué cola
    async for ev in h.fetch_history_events():
        if ev.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED:
            sa = ev.activity_task_scheduled_event_attributes
            scheduled[ev.event_id] = {"activity": sa.activity_type.name, "task_queue": sa.task_queue.name}
        attr = fail_types.get(ev.event_type)
        if attr:
            a = getattr(ev, attr)
            msg = a.failure.message if a.HasField("failure") else ""
            cause = a.failure.cause.message if a.HasField("failure") and a.failure.HasField("cause") else ""
            failures.append(
                {
                    "event_id": ev.event_id,
                    "type": EventType.Name(ev.event_type).removeprefix("EVENT_TYPE_"),
                    "at": _ts(ev.event_time),
                    **scheduled.get(getattr(a, "scheduled_event_id", 0), {}),
                    "message": msg[:1000],
                    **({"cause": cause[:1000]} if cause else {}),
                }
            )
    pend = _pending(desc.raw_description)
    return {
        "workflow_id": workflow_id,
        "type": desc.workflow_type,
        "status": status,
        "task_queue": desc.task_queue,
        "started_at": desc.start_time.isoformat() if desc.start_time else None,
        "closed_at": desc.close_time.isoformat() if desc.close_time else None,
        "pending_activities": pend,
        "diagnosis": [d for d in (_diagnose(p) for p in pend) if d],
        "failures": failures[-10:],
    }
