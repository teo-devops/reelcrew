"""Fachada de control usada por la API, por studio-mcp y por el puente de Kitsu (mismas operaciones)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from temporalio.client import Client, WorkflowExecutionStatus, WorkflowFailureError
from temporalio.common import SearchAttributePair, TypedSearchAttributes

from studio import telemetry
from studio.config import get_settings
from studio.models import Approval, Brief, CapabilityJob, CapabilityResult, Control, GateInfo
from studio.orchestrator.worker import connect
from studio.orchestrator.workflows import (
    SA_CAMPAIGN,
    CampaignWorkflow,
    CapabilityJobWorkflow,
    DeliverableWorkflow,
    StatusView,
)


class GateError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _owner(gate_id: str) -> str:
    """gate_id = "<workflow_id>:<clave>:<n>" -> workflow dueño del gate."""
    return gate_id.split(":", 1)[0]


class Studio:
    def __init__(self, client: Client) -> None:
        self.c = client

    @classmethod
    async def create(cls) -> Studio:
        return cls(await connect())

    # ------------------------------------------------------------ campañas
    async def submit(self, brief: Brief) -> str:
        from opentelemetry import trace

        wid = f"cmp-{brief.id.removeprefix('brf_')}"
        s = get_settings()
        if not brief.max_budget_usd:     # el tope queda en el brief (historial): el workflow no lee config
            brief = brief.model_copy(update={"max_budget_usd": s.max_budget_usd_per_campaign})
        # Span raíz de la campaña: todo lo que pase (workflows, activities, agentes) cuelga de esta traza.
        with trace.get_tracer("studio.api").start_as_current_span(
                f"campaign {wid}", attributes={"studio.campaign_id": wid, "studio.title": brief.title}):
            memo = {"title": brief.title, "videos": len(brief.effective_videos()),
                    "submitted_at": datetime.now(UTC).isoformat(),
                    "trace_url": telemetry.trace_url(telemetry.current_trace_id())}
            sa = TypedSearchAttributes([SearchAttributePair(SA_CAMPAIGN, wid)]) \
                if s.temporal_search_attributes else None
            await self.c.start_workflow(CampaignWorkflow.run, brief, id=wid, task_queue=s.queue_agents,
                                        memo=memo, search_attributes=sa)
        return wid

    async def list_campaigns(self, limit: int = 50, running_only: bool = False) -> list[dict[str, Any]]:
        """Campañas recientes con lo que necesita una lista: título, etapa, gates pendientes y coste.

        Solo las que siguen en marcha se consultan (en paralelo); las cerradas salen de los datos de
        visibilidad, sin obligar a un worker a reproducir su historial.
        """
        q = 'WorkflowType="CampaignWorkflow"' + (' AND ExecutionStatus="Running"' if running_only else "")
        rows: list[dict[str, Any]] = []
        async for wf in self.c.list_workflows(q, limit=limit):
            memo = await wf.memo()
            status = WorkflowExecutionStatus(wf.status).name if wf.status else "UNKNOWN"
            rows.append({
                "campaign_id": wf.id, "title": memo.get("title", wf.id), "videos": memo.get("videos", 1),
                "created_at": wf.start_time.isoformat() if wf.start_time else None,
                "temporal_status": status,
                "stage": None if status == "RUNNING" else status.lower(), "pending_gates": 0, "cost_usd": None,
            })

        async def live(row: dict[str, Any]) -> None:
            try:
                st = await self.status(row["campaign_id"])
                row |= {"stage": st["stage"], "cost_usd": st["cost_usd"],
                        "pending_gates": len(await self.pending_gates(row["campaign_id"], status=st))}
            except Exception:  # noqa: BLE001 - sin worker que responda: se queda lo de visibilidad
                pass
        await asyncio.gather(*(live(r) for r in rows if r["temporal_status"] == "RUNNING"))
        return rows

    async def status(self, campaign_id: str) -> dict:
        h = self.c.get_workflow_handle(campaign_id)
        desc = await h.describe()
        view: StatusView = await h.query(CampaignWorkflow.status)
        children = {}
        for cid in view.children:
            try:
                children[cid] = (await self.c.get_workflow_handle(cid).query(DeliverableWorkflow.status)).model_dump()
            except Exception as e:  # noqa: BLE001 - el child puede haber terminado
                children[cid] = {"error": str(e)}
        memo = await desc.memo()
        # Coste en vivo: lo que llevan los entregables mientras producen (la campaña lo suma al final).
        live_cost = sum(c.get("cost_usd", 0.0) for c in children.values() if isinstance(c.get("cost_usd"), float))
        view.cost_usd = max(view.cost_usd, live_cost)
        if not any(view.cost_by_role.values()):
            for c in children.values():
                for role, usd in (c.get("cost_by_role") or {}).items():
                    view.cost_by_role[role] = view.cost_by_role.get(role, 0.0) + usd
        s = get_settings()
        links = {"temporal": f"{s.temporal_ui_url}/namespaces/{s.temporal_namespace}/workflows/{campaign_id}",
                 "langfuse": memo.get("trace_url", ""),
                 "lakefs": f"{s.lakefs_ui_url}/repositories/{s.lakefs_repo}/objects?ref=campaign-{campaign_id}",
                 "kitsu": s.kitsu_public_url if s.kitsu_url else ""}
        return {"campaign": campaign_id, "temporal_status": WorkflowExecutionStatus(desc.status).name,
                **view.model_dump(), "children_status": children, "links": links}

    # ------------------------------------------------------------ gates
    async def pending_gates(self, campaign_id: str, status: dict | None = None) -> list[str]:
        st = status or await self.status(campaign_id)
        gates = list(st["pending_gates"])
        for ch in st["children_status"].values():
            gates += ch.get("pending_gates", [])
        return gates

    async def gates(self, campaign_id: str) -> list[GateInfo]:
        """Todos los gates de la campaña y de sus entregables (pendientes y resueltos)."""
        h = self.c.get_workflow_handle(campaign_id)
        view: StatusView = await h.query(CampaignWorkflow.status)
        out: list[GateInfo] = list(await h.query(CampaignWorkflow.gates))

        async def child(cid: str) -> list[GateInfo]:
            try:
                return list(await self.c.get_workflow_handle(cid).query(DeliverableWorkflow.gates))
            except Exception:  # noqa: BLE001
                return []
        for gs in await asyncio.gather(*(child(c) for c in view.children)):
            out += gs
        return out

    async def gate(self, gate_id: str) -> dict[str, Any] | None:
        """Un gate con su historial (revisiones anteriores de la misma serie, con sus notas)."""
        owner = _owner(gate_id)
        q = DeliverableWorkflow.gates if "--" in owner else CampaignWorkflow.gates
        gates: list[GateInfo] = list(await self.c.get_workflow_handle(owner).query(q))
        g = next((x for x in gates if x.id == gate_id), None)
        if g is None:
            return None
        history = [x.model_dump(mode="json", include={"id", "status", "decided_by", "notes"})
                   for x in gates if x.series == g.series and x.id != g.id and x.status != "pending"]
        return {**g.model_dump(mode="json"), "history": history}

    async def decide(self, gate_id: str, approved: bool, notes: str = "", by: str = "human",
                     action: str = "") -> None:
        """Decisión de una persona desde la web o el MCP, con las mismas comprobaciones en las dos puertas.

        `action` vale en gates de fallo (retry | skip | abort) y en la sesión de Resolve (skip = seguir sin
        Resolve, con el master ffmpeg). Vacío = approved decide."""
        if action and action not in ("retry", "skip", "abort"):
            raise GateError(422, f"Acción desconocida '{action}': retry, skip o abort")
        if not approved and not action and not notes.strip():
            raise GateError(422, "Para rechazar hacen falta notas: son el feedback que recibe el agente")
        g = await self.gate(gate_id)
        if g is None:
            raise GateError(404, f"Gate no encontrado: {gate_id}")
        if g["status"] != "pending":
            raise GateError(409, f"Este gate ya está resuelto ({g['status']} por {g['decided_by']})")
        if g["review_in"] == "kitsu":
            raise GateError(409, "Este gate se revisa en Kitsu")
        if action and g["kind"] == "resolve-session":
            if action != "skip":
                raise GateError(422, "En la sesión de Resolve solo vale 'skip' (seguir sin Resolve)")
            approved = False
        elif action and g["kind"] != "task-failed":
            raise GateError(422, "Las acciones retry/skip/abort solo valen en gates de fallo")
        elif action == "skip" and not g.get("payload", {}).get("can_skip"):
            raise GateError(409, "No se puede saltar: otras tareas dependen de esta")
        await self.approve(gate_id, approved, notes, by, action)

    async def approve(self, gate_id: str, approved: bool, notes: str = "", by: str = "human",
                      action: str = "") -> None:
        workflow_id = _owner(gate_id)
        signal = CampaignWorkflow.approve if "--" not in workflow_id else DeliverableWorkflow.approve
        await self.c.get_workflow_handle(workflow_id).signal(
            signal, Approval(gate_id=gate_id, approved=approved, notes=notes, by=by, action=action))

    async def control(self, campaign_id: str, action: str, by: str, reason: str = "") -> dict:
        """Pausar, reanudar o cancelar una campaña en marcha (se propaga a sus entregables)."""
        if action == "cancel" and not reason.strip():
            raise GateError(422, "Para cancelar hace falta un motivo: queda en el historial")
        st = await self.status(campaign_id)
        if st.get("temporal_status") not in (None, "", "RUNNING"):
            raise GateError(409, f"La campaña no está en marcha ({st.get('temporal_status')})")
        if st.get("cancelled"):
            raise GateError(409, "La campaña ya está cancelada")
        await self.c.get_workflow_handle(campaign_id).signal(
            CampaignWorkflow.control, Control(action=action, by=by, reason=reason))  # type: ignore[arg-type]
        return {"campaign_id": campaign_id, "action": action}

    # ------------------------------------------------------------ jobs de capacidades
    async def submit_job(self, job: CapabilityJob) -> str:
        wid = f"job-{job.id.removeprefix('job_')}"
        # Memo: lo que necesita una lista de jobs sin reproducir su historial
        memo = {"capability": job.capability, "provider": job.provider or "", "campaign_id": job.campaign_id,
                "project": job.project, "branch": job.branch, "requested_by": job.requested_by,
                "template": str(job.params.get("template") or ""),
                "submitted_at": datetime.now(UTC).isoformat()}
        await self.c.start_workflow(CapabilityJobWorkflow.run, job, id=wid,
                                    task_queue=get_settings().queue_agents, memo=memo)
        return wid

    async def list_jobs(self, limit: int = 50, campaign_id: str = "") -> list[dict[str, Any]]:
        """Jobs de capacidades recientes (generación, previews, conformados, renders) desde visibilidad."""
        rows: list[dict[str, Any]] = []
        async for wf in self.c.list_workflows('WorkflowType="CapabilityJobWorkflow"', limit=limit):
            memo = await wf.memo()
            if campaign_id and memo.get("campaign_id") != campaign_id:
                continue
            rows.append({
                "job": wf.id, "status": WorkflowExecutionStatus(wf.status).name if wf.status else "UNKNOWN",
                "capability": memo.get("capability", ""), "provider": memo.get("provider", ""),
                "template": memo.get("template", ""), "campaign_id": memo.get("campaign_id", ""),
                "project": memo.get("project", ""), "branch": memo.get("branch", ""),
                "requested_by": memo.get("requested_by", ""),
                "started_at": wf.start_time.isoformat() if wf.start_time else None,
                "closed_at": wf.close_time.isoformat() if wf.close_time else None,
            })
        return rows

    async def get_job(self, job_wid: str, wait_s: float = 0) -> dict:
        """Espera hasta wait_s; si no ha terminado devuelve el estado (el job sigue vivo en Temporal)."""
        # Sin result_type, result() devuelve un dict y no un CapabilityResult
        h = self.c.get_workflow_handle(job_wid, result_type=CapabilityResult)
        try:
            res: CapabilityResult = await asyncio.wait_for(h.result(), timeout=max(wait_s, 0.1))
            return {"job": job_wid, "status": "COMPLETED", "result": res.model_dump(mode="json")}
        except WorkflowFailureError as e:
            # WorkflowFailure -> ActivityError ("Activity task failed") -> la causa real del adaptador
            chain, err = [], e.cause or e
            while err is not None and len(chain) < 6:
                chain.append(str(err))
                err = getattr(err, "cause", None)
            return {"job": job_wid, "status": "FAILED", "error": chain[-1], "error_chain": chain}
        except TimeoutError:
            desc = await h.describe()
            return {"job": job_wid, "status": WorkflowExecutionStatus(desc.status).name,
                    "hint": "Sigue en cola o ejecutándose; vuelve a consultar con get_job."}

    # ------------------------------------------------------------ laboratorio de voz (lotes A/B)
    async def start_voice_batch(self, inp: Any) -> str:
        """Lanza un VoiceBatchWorkflow (studio.voice.takes.BatchInput). Devuelve su workflow id."""
        from studio.orchestrator.voice_batch import VoiceBatchWorkflow

        wid = f"vbatch-{inp.voice_id}-{inp.batch_id}"
        memo = {"voice_id": inp.voice_id, "version": inp.version, "batch_id": inp.batch_id,
                "branch": inp.branch, "requested_by": inp.requested_by, "takes": len(inp.takes),
                "text": inp.text[:120], "submitted_at": datetime.now(UTC).isoformat()}
        await self.c.start_workflow(VoiceBatchWorkflow.run, inp, id=wid,
                                    task_queue=get_settings().queue_agents, memo=memo)
        return wid

    async def voice_batches(self, voice_id: str, limit: int = 30) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        query = f'WorkflowType="VoiceBatchWorkflow" AND WorkflowId STARTS_WITH "vbatch-{voice_id}-"'
        async for wf in self.c.list_workflows(query, limit=limit):
            memo = await wf.memo()
            rows.append({**memo, "workflow_id": wf.id,
                         "status": WorkflowExecutionStatus(wf.status).name if wf.status else "UNKNOWN",
                         "started_at": wf.start_time.isoformat() if wf.start_time else None})
        return rows

    async def voice_batch(self, voice_id: str, batch_id: str) -> dict[str, Any]:
        """Estado en vivo del lote (query) o su resultado si ya terminó."""
        from studio.orchestrator.voice_batch import VoiceBatchWorkflow
        from studio.voice.takes import BatchSnapshot

        h = self.c.get_workflow_handle(f"vbatch-{voice_id}-{batch_id}", result_type=BatchSnapshot)
        desc = await h.describe()
        if desc.status == WorkflowExecutionStatus.RUNNING:
            snap = await h.query(VoiceBatchWorkflow.snapshot)
        else:
            snap = await h.result()
        return snap.model_dump(mode="json") if snap is not None else {}
