"""Workflows de Temporal (deterministas). Definen el 'cómo se coordina', nunca el 'cómo se hace'.

CampaignWorkflow  (1 por brief)
  ├─ rama lakeFS de campaña
  ├─ bronze -> silver (enriquecimiento determinista, material de todos los vídeos)
  ├─ creative-director -> CreativePlan (entregables por vídeo × plataforma) ──[gate humano: plan creativo]
  ├─ producer -> ProductionPlan (N TaskGraphs)
  ├─ fan-out: N × DeliverableWorkflow en paralelo (child workflows independientes)
  │     └─ DAG por oleadas · gates humanos por tarea (web o Kitsu) · bucle de revisión · QA · bucle QA
  ├─ [gate humano: revisión final]
  └─ merge rama -> main = promoción a GOLD

Cada gate guarda un GateInfo (qué revisar, dónde, cómo acabó) consultable con la query `gates`.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from pydantic import BaseModel, Field
from temporalio import workflow
from temporalio.common import RetryPolicy, SearchAttributeKey, SearchAttributePair, TypedSearchAttributes
from temporalio.exceptions import ActivityError, TimeoutType
from temporalio.exceptions import TimeoutError as TemporalTimeoutError

with workflow.unsafe.imports_passed_through():
    from studio.models import (
        Approval,
        AssetRef,
        Brief,
        CapabilityJob,
        CapabilityResult,
        CreativePlan,
        DeliverableSpec,
        GateInfo,
        GateKind,
        KitsuRef,
        QAReport,
        TaskGraph,
        TaskResult,
        TaskStatus,
        VideoTopic,
    )
    from studio.orchestrator import activities as acts
    from studio.orchestrator import dag
    from studio.platforms import queue_for_role, review_target

AGENT_RETRY = RetryPolicy(initial_interval=timedelta(seconds=10), backoff_coefficient=2.0, maximum_attempts=3)
MAX_REVISIONS = 3
MAX_QA_LOOPS = 2

# Search attributes (filtros en Temporal UI). Se usan solo si la campaña arrancó con `CampaignId`
# (lo pone el cliente cuando STUDIO_TEMPORAL_SEARCH_ATTRIBUTES=true): la decisión sale del historial,
# nunca de la configuración del worker, para que el replay sea determinista.
SA_CAMPAIGN = SearchAttributeKey.for_keyword("CampaignId")
SA_VIDEO = SearchAttributeKey.for_keyword("VideoId")
SA_PLATFORM = SearchAttributeKey.for_keyword("Platform")
SA_STAGE = SearchAttributeKey.for_keyword("Stage")


class DeliverableInput(BaseModel):
    campaign_id: str
    branch: str
    brief: Brief
    plan: CreativePlan
    deliverable: DeliverableSpec
    graph: TaskGraph
    video: VideoTopic | None = None
    silver_assets: list[AssetRef] = []
    review: dict = {}                 # destino de cada gate, fijado al arrancar la campaña
    search_attributes: bool = False   # la campaña usa search attributes (heredado)


class DeliverableOutcome(BaseModel):
    deliverable_id: str
    video_id: str = ""
    qa: QAReport | None
    results: list[TaskResult]
    cost_usd: float
    cost_by_role: dict[str, float] = Field(default_factory=dict)


class StatusView(BaseModel):
    stage: str
    pending_gates: list[str] = Field(default_factory=list)
    tasks: dict[str, str] = Field(default_factory=dict)
    children: list[str] = Field(default_factory=list)
    cost_usd: float = 0.0
    cost_by_role: dict[str, float] = Field(default_factory=dict)
    # Contexto para las interfaces (web, MCP): qué es este workflow, no solo cómo va.
    title: str = ""
    videos: list[dict] = Field(default_factory=list)
    creative_plan: dict | None = None
    generation_providers: dict[str, str] = Field(default_factory=dict)
    video_id: str = ""
    deliverable: dict | None = None
    graph: dict | None = None
    qa: dict | None = None


class _Gates:
    """Mixin: aprobaciones humanas vía signals; qué revisar y cómo acabó vía query `gates`."""

    _status: StatusView

    def _init_gates(self) -> None:
        self._approvals: dict[str, Approval] = {}
        self._pending: set[str] = set()
        self._gates: dict[str, GateInfo] = {}
        self._sa = False
        self._review: dict = {}

    def _receive(self, a: Approval) -> None:
        # Solo cuenta para un gate que está esperando: un signal anticipado (o repetido) no aprueba
        # en diferido un gate que aún no existe.
        if a.gate_id in self._pending:
            self._approvals[a.gate_id] = a

    def _set_stage(self, stage: str) -> None:
        self._status.stage = stage
        if self._sa:
            workflow.upsert_search_attributes([SA_STAGE.value_set(stage)])

    def _add_cost(self, role: str, usd: float) -> None:
        self._status.cost_usd += usd
        self._status.cost_by_role[role] = self._status.cost_by_role.get(role, 0.0) + usd

    async def _wait_gate(self, info: GateInfo, timeout: timedelta = timedelta(days=14)) -> Approval:
        if info.review_in == "kitsu":
            try:
                ref: KitsuRef = await workflow.execute_activity(
                    acts.publish_gate_to_kitsu, info, task_queue=queue_for_role("producer"),
                    start_to_close_timeout=timedelta(minutes=20), heartbeat_timeout=timedelta(minutes=2),
                    retry_policy=AGENT_RETRY)
            except ActivityError as e:
                # Kitsu caído no tumba la campaña: el gate se revisa en la web y queda dicho por qué.
                workflow.logger.warning("gate %s: Kitsu no disponible (%s); se revisa en la web", info.id, e)
                ref = KitsuRef()
                info.notes = "Kitsu no disponible al publicar este gate: se revisa en la web."
            if ref.url:
                info.kitsu_url, info.kitsu_task_id = ref.url, ref.task_id
            else:
                info.review_in = "web"      # Kitsu no configurado o caído: se revisa en la web
        self._gates[info.id] = info
        self._pending.add(info.id)
        try:
            await workflow.wait_condition(lambda: info.id in self._approvals, timeout=timeout)
            ap = self._approvals.pop(info.id)
        except TimeoutError:
            ap = Approval(gate_id=info.id, approved=False, notes="timeout sin respuesta", by="system")
        finally:
            self._pending.discard(info.id)
        info.status = "approved" if ap.approved else ("timeout" if ap.by == "system" else "rejected")
        info.decided_by, info.notes = ap.by, ap.notes or info.notes
        return ap

    def _gates_view(self) -> list[GateInfo]:
        return list(self._gates.values())


# =====================================================================================
@workflow.defn
class DeliverableWorkflow(_Gates):
    def __init__(self) -> None:
        self._init_gates()
        self._gate_seq: dict[str, int] = {}
        self._status = StatusView(stage="init")

    @workflow.signal
    def approve(self, a: Approval) -> None:
        self._receive(a)

    @workflow.query
    def status(self) -> StatusView:
        self._status.pending_gates = sorted(self._pending)
        return self._status

    @workflow.query
    def gates(self) -> list[GateInfo]:
        return self._gates_view()

    async def _exec(self, inp: DeliverableInput, task_id: str, results: dict[str, TaskResult],
                    feedback: str = "") -> TaskResult:
        task = next(t for t in inp.graph.tasks if t.id == task_id)
        upstream = [results[d] for d in task.depends_on if d in results]
        gated = task.human_gate and inp.brief.require_human_gates
        res: TaskResult | None = None
        for rev in range(MAX_REVISIONS + 1):
            self._status.tasks[task_id] = TaskStatus.RUNNING
            res = await workflow.execute_activity(
                acts.run_task,
                acts.TaskInput(campaign_id=inp.campaign_id, branch=inp.branch, brief=inp.brief, plan=inp.plan,
                               deliverable=inp.deliverable, task=task, upstream=upstream, video=inp.video,
                               silver_assets=inp.silver_assets, feedback=feedback),
                task_queue=queue_for_role(task.role),
                start_to_close_timeout=timedelta(hours=2),
                heartbeat_timeout=timedelta(minutes=10),
                retry_policy=RetryPolicy(maximum_attempts=task.max_retries + 1,
                                         initial_interval=timedelta(seconds=15)),
            )
            self._add_cost(str(task.role), res.cost_usd)
            if not gated or res.status != TaskStatus.DONE:
                break
            # Gate humano + bucle de revisión: rechazo con notas => el mismo rol rehace
            self._status.tasks[task_id] = TaskStatus.AWAITING_APPROVAL
            n = self._gate_seq.get(task_id, 0)
            self._gate_seq[task_id] = n + 1
            ap = await self._wait_gate(GateInfo(
                id=f"{workflow.info().workflow_id}:{task_id}:{n}", kind=GateKind.TASK,
                title=f"{task.role}: {task.objective}"[:160], campaign_id=inp.campaign_id,
                video_id=inp.deliverable.video_id, deliverable_id=inp.deliverable.id, task_id=task_id,
                role=str(task.role), review_in=review_target("task", str(task.role), inp.review),
                payload=res.model_dump(mode="json"), acceptance_criteria=list(task.acceptance_criteria)))
            if ap.approved:
                break
            if ap.by == "system":            # caducó sin respuesta: no se rehace el trabajo
                res.status = TaskStatus.REJECTED
                break
            feedback = f"Feedback humano: {ap.notes}"
            if rev == MAX_REVISIONS:
                res.status = TaskStatus.REJECTED
        assert res is not None
        self._status.tasks[task_id] = res.status
        return res

    @workflow.run
    async def run(self, inp: DeliverableInput) -> DeliverableOutcome:
        self._sa, self._review = inp.search_attributes, inp.review
        self._status.title = inp.deliverable.name
        self._status.video_id = inp.deliverable.video_id
        self._status.deliverable = inp.deliverable.model_dump(mode="json")
        self._status.graph = inp.graph.model_dump(mode="json")
        self._status.tasks = {t.id: TaskStatus.PENDING for t in inp.graph.tasks}
        self._set_stage("producing")
        results: dict[str, TaskResult] = {}

        def outcome(qa: QAReport | None) -> DeliverableOutcome:
            return DeliverableOutcome(deliverable_id=inp.deliverable.id, video_id=inp.deliverable.video_id, qa=qa,
                                      results=list(results.values()), cost_usd=self._status.cost_usd,
                                      cost_by_role=dict(self._status.cost_by_role))

        # Ejecución por oleadas: todo lo que no depende entre sí corre en paralelo
        for wave in dag.topo_order(inp.graph):
            outs = await asyncio.gather(*(self._exec(inp, tid, results) for tid in wave))
            for r in outs:
                results[r.task_id] = r
                if r.status in (TaskStatus.FAILED, TaskStatus.REJECTED):
                    self._set_stage("failed")
                    return outcome(None)

        # QA + bucle de corrección sobre las tareas hoja
        qa: QAReport | None = None
        for loop in range(MAX_QA_LOOPS + 1):
            self._set_stage(f"qa#{loop}")
            qa = await workflow.execute_activity(
                acts.qa_deliverable,
                acts.QAInput(campaign_id=inp.campaign_id, branch=inp.branch, deliverable=inp.deliverable,
                             results=list(results.values())),
                task_queue=queue_for_role("qa-supervisor"),
                start_to_close_timeout=timedelta(minutes=30), retry_policy=AGENT_RETRY,
            )
            self._status.qa = qa.model_dump(mode="json")
            if qa.passed or loop == MAX_QA_LOOPS:
                break
            fb = "QA bloqueante:\n" + "\n".join(qa.blocking_issues)
            fixes = await asyncio.gather(*(self._exec(inp, t.id, results, feedback=fb)
                                           for t in dag.leaves(inp.graph)))
            for r in fixes:
                results[r.task_id] = r

        self._set_stage("qa_passed" if qa and qa.passed else "qa_failed")
        return outcome(qa)


# =====================================================================================
@workflow.defn
class CampaignWorkflow(_Gates):
    def __init__(self) -> None:
        self._init_gates()
        self._status = StatusView(stage="init")

    @workflow.signal
    def approve(self, a: Approval) -> None:
        self._receive(a)

    @workflow.query
    def status(self) -> StatusView:
        self._status.pending_gates = sorted(self._pending)
        return self._status

    @workflow.query
    def gates(self) -> list[GateInfo]:
        return self._gates_view()

    @workflow.run
    async def run(self, brief: Brief) -> dict:
        cid = workflow.info().workflow_id
        opts = dict(start_to_close_timeout=timedelta(hours=1), retry_policy=AGENT_RETRY)
        self._sa = workflow.info().typed_search_attributes.get(SA_CAMPAIGN) is not None
        self._review = await workflow.execute_local_activity(
            acts.resolve_review_targets, start_to_close_timeout=timedelta(seconds=30))
        videos = {v.id: v for v in brief.effective_videos()}
        self._status.title = brief.title
        self._status.videos = [v.model_dump(mode="json") for v in videos.values()]
        self._status.generation_providers = dict(brief.generation_providers)

        self._set_stage("branch")
        branch = await workflow.execute_activity(acts.prepare_campaign_branch, cid,
                                                 task_queue=queue_for_role("data-wrangler"), **opts)

        self._set_stage("silver")
        silver = await workflow.execute_activity(
            acts.enrich_to_silver, args=[cid, branch, brief.all_source_assets()],
            task_queue=queue_for_role("data-wrangler"),
            start_to_close_timeout=timedelta(hours=6), heartbeat_timeout=timedelta(minutes=15),
            retry_policy=AGENT_RETRY)

        # --- Dirección: plan creativo con gate humano y bucle de revisión
        self._set_stage("creative_plan")
        notes = ""
        plan_ok = not brief.require_human_gates
        for rev in range(MAX_REVISIONS):
            b = brief if not notes else brief.model_copy(update={"constraints": brief.constraints + [notes]})
            plan = await workflow.execute_activity(acts.plan_creative, args=[b, silver],
                                                   task_queue=queue_for_role("creative-director"), **opts)
            self._status.creative_plan = plan.model_dump(mode="json")
            if not brief.require_human_gates:
                break
            ap = await self._wait_gate(GateInfo(
                id=f"{cid}:creative-plan:r{rev}", kind=GateKind.CREATIVE_PLAN, title="Plan creativo",
                campaign_id=cid, review_in=review_target("creative-plan", cfg=self._review),
                payload={"plan": plan.model_dump(mode="json"), "videos": self._status.videos}))
            if ap.approved:
                plan_ok = True
                break
            if ap.by == "system":            # caducó: no se regenera el plan
                break
            notes = f"Feedback del director humano (rev {rev}): {ap.notes}"
        if not plan_ok:
            # Sin plan aprobado no se produce nada (ni tras agotar revisiones ni si caducó).
            self._set_stage("rejected")
            return {"campaign": cid, "promoted": False, "notes": "Plan creativo no aprobado",
                    "cost_usd": self._status.cost_usd}

        # --- Control: descomposición en grafos independientes
        self._set_stage("production_plan")
        prod = await workflow.execute_activity(acts.plan_production, args=[brief, plan],
                                               task_queue=queue_for_role("producer"), **opts)

        # --- Fan-out: un child workflow por entregable (vídeo × plataforma)
        self._set_stage("producing")
        first_video = next(iter(videos))
        specs = {d.id: (d if d.video_id in videos else d.model_copy(update={"video_id": first_video}))
                 for d in plan.deliverables}
        handles = []
        for g in prod.graphs:
            d = specs[g.deliverable_id]
            child_id = f"{cid}--{d.video_id}--{g.deliverable_id}"
            self._status.children.append(child_id)
            sa = TypedSearchAttributes([
                SearchAttributePair(SA_CAMPAIGN, cid), SearchAttributePair(SA_VIDEO, d.video_id),
                SearchAttributePair(SA_PLATFORM, d.platform)]) if self._sa else None
            handles.append(await workflow.start_child_workflow(
                DeliverableWorkflow.run,
                DeliverableInput(campaign_id=cid, branch=branch, brief=brief, plan=plan, deliverable=d, graph=g,
                                 video=videos[d.video_id], silver_assets=silver, review=self._review,
                                 search_attributes=self._sa),
                id=child_id, search_attributes=sa,
            ))
        outcomes: list[DeliverableOutcome] = list(await asyncio.gather(*handles))
        self._status.cost_usd = sum(o.cost_usd for o in outcomes)
        for o in outcomes:
            for role, usd in o.cost_by_role.items():
                self._status.cost_by_role[role] = self._status.cost_by_role.get(role, 0.0) + usd

        approved = [o for o in outcomes if o.qa and o.qa.passed]
        failed = [o.deliverable_id for o in outcomes if o not in approved]
        if brief.require_human_gates and approved:
            self._set_stage("final_review")
            ap = await self._wait_gate(GateInfo(
                id=f"{cid}:final-review:0", kind=GateKind.FINAL_REVIEW, title="Revisión final de la campaña",
                campaign_id=cid, review_in=review_target("final-review", cfg=self._review),
                payload={"approved": [{"deliverable_id": o.deliverable_id, "video_id": o.video_id,
                                       "platform": specs[o.deliverable_id].platform,
                                       "name": specs[o.deliverable_id].name,
                                       "qa": o.qa.model_dump(mode="json") if o.qa else None,
                                       "outputs": [a.model_dump(mode="json") for r in o.results for a in r.outputs]}
                                      for o in approved],
                         "failed": failed}))
            if not ap.approved:
                self._set_stage("rejected")
                return {"campaign": cid, "promoted": False, "notes": ap.notes}

        self._set_stage("promote_gold")
        manifests = [{"deliverable_id": o.deliverable_id, "video_id": o.video_id, "version": 1,
                      "platform": specs[o.deliverable_id].platform,
                      "outputs": [a.model_dump(mode="json") for r in o.results for a in r.outputs],
                      "qa": o.qa.model_dump(mode="json") if o.qa else None} for o in approved]
        ref = ""
        if manifests:
            ref = await workflow.execute_activity(acts.promote_to_gold, args=[cid, branch, manifests],
                                                  task_queue=queue_for_role("qa-supervisor"), **opts)
        self._set_stage("done")
        return {"campaign": cid, "promoted": bool(manifests), "gold_ref": ref,
                "delivered": [m["deliverable_id"] for m in manifests],
                "failed": failed, "cost_usd": self._status.cost_usd,
                "cost_by_role": self._status.cost_by_role}


# =====================================================================================
@workflow.defn
class CapabilityJobWorkflow:
    """Job durable contra una herramienta (ComfyUI, NLE, ffmpeg...).

    El agente lo lanza vía MCP `capabilities` y puede desconectarse: el job sigue en Temporal.
    Si no hay ningún worker edge libre para esa cola (GPU ocupada / workstation apagada),
    el job ESPERA en cola en lugar de saturar la máquina: backpressure natural.
    """

    @workflow.run
    async def run(self, job: CapabilityJob) -> CapabilityResult:
        # Ruta fijada en el historial: provider elegido (explícito > campaña > rol > plantilla > defecto)
        route: dict = await workflow.execute_local_activity(
            acts.route_capability, job, start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(maximum_attempts=1))
        overflow: dict | None = route.get("overflow")
        try:
            res = await self._exec(route["activity"], route["queue"],
                                   job.model_copy(update={"provider": route["provider"]}),
                                   # con desborde configurado, no se espera indefinidamente a la GPU propia
                                   timedelta(seconds=overflow["after_s"]) if overflow else timedelta(hours=24))
        except ActivityError as e:
            starved = isinstance(e.cause, TemporalTimeoutError) and e.cause.type == TimeoutType.SCHEDULE_TO_START
            if not (overflow and starved):
                raise
            workflow.logger.info("job %s: %s sin worker libre en %ss -> desborde a %s",
                                 job.id, route["provider"], overflow["after_s"], overflow["provider"])
            res = await self._exec(overflow["activity"], overflow["queue"],
                                   job.model_copy(update={"provider": overflow["provider"]}), timedelta(hours=1))
            res.detail = {**res.detail, "overflow_from": route["provider"]}
        res.detail = {**res.detail, "route_reason": route["reason"]}
        return res

    async def _exec(self, activity_name: str, queue: str, job: CapabilityJob,
                    schedule_to_start: timedelta) -> CapabilityResult:
        return await workflow.execute_activity(
            activity_name, job,
            task_queue=queue,
            result_type=CapabilityResult,
            schedule_to_start_timeout=schedule_to_start,     # esperar a que haya GPU/estación libre
            start_to_close_timeout=timedelta(hours=3),
            heartbeat_timeout=timedelta(minutes=5),
            retry_policy=RetryPolicy(initial_interval=timedelta(seconds=30), maximum_attempts=3,
                                     non_retryable_error_types=["ValueError", "KeyError", "ContentRejected"]),
        )
