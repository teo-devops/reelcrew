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
        Control,
        CreativePlan,
        DeliverableSpec,
        GateInfo,
        GateKind,
        KitsuRef,
        PackageInput,
        QAReport,
        ResolveSession,
        ResolveSessionInput,
        Role,
        TaskGraph,
        TaskResult,
        TaskStatus,
        VideoTopic,
    )
    from studio.orchestrator import activities as acts
    from studio.orchestrator import dag
    from studio.platforms import queue_for_role, resolve_capability, review_target
    from studio.publish import next_master_path

AGENT_RETRY = RetryPolicy(initial_interval=timedelta(seconds=10), backoff_coefficient=2.0, maximum_attempts=3)
# run_role late cada 30 s: tres latidos perdidos = el agente (o su worker) ha muerto
AGENT_HEARTBEAT = timedelta(minutes=2)
MAX_REVISIONS = 3
MAX_QA_LOOPS = 2
# Comportamiento de ADR-0007 (planificador por tareas listas, gates de fallo y presupuesto, pausa y
# cancelación, QA dirigido). Las campañas que empezaron antes siguen su camino original en el replay.
V2 = "orchestration-v2"
RETRY_NOTES = "failure-retry-notes"   # reintentar un gate de fallo pasa las notas de la persona al agente
PUBLISH_PACKAGE = "publish-package"   # tras QA: variantes por red + publish.json (fase 5)
RESOLVE_SESSION = "resolve-session"   # sesión interactiva en Resolve antes del QA (ADR-0010)
EAGER_FAILURE = "eager-failure-gate"  # el gate de fallo se abre al fallar, sin esperar a las otras ramas
ENRICH_TRANSCRIBE = "enrich-transcribe"   # transcripción y escenas de cada vídeo dentro del enriquecimiento
ENRICH_SEMANTICS = "enrich-semantics"     # capa semántica de cada transcripción (ADR-0011)
MEDIA_QUEUE = "studio-media"
RESOLVE_JOBS_QUEUE = "resolve-jobs"
RESOLVE_SESSION_TTL = timedelta(hours=48)
CANCELLED_BY = "system:cancel"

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
    budget_usd: float = 0.0           # parte del presupuesto de la campaña para este entregable; 0 = sin tope
    control: Control | None = None    # estado heredado (p. ej. la campaña estaba en pausa al lanzarlo)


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
    paused: bool = False
    cancelled: bool = False
    budget_usd: float = 0.0


class _Gates:
    """Mixin: aprobaciones humanas vía signals; qué revisar y cómo acabó vía query `gates`."""

    _status: StatusView

    def _init_gates(self) -> None:
        self._approvals: dict[str, Approval] = {}
        self._pending: set[str] = set()
        self._gates: dict[str, GateInfo] = {}
        self._sa = False
        self._review: dict = {}
        self._v2 = False
        self._paused = False
        self._cancel: Control | None = None

    def _apply_control(self, c: Control) -> None:
        if self._cancel is not None:
            return                              # cancelar es definitivo
        if c.action == "cancel":
            self._cancel = c
        else:
            self._paused = c.action == "pause"
        self._status.paused, self._status.cancelled = self._paused, self._cancel is not None

    async def _hold(self) -> bool:
        """Punto de control antes de lanzar trabajo: espera mientras haya pausa. False = cancelada."""
        if not self._v2:
            return True
        await workflow.wait_condition(lambda: not self._paused or self._cancel is not None)
        return self._cancel is None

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
            await workflow.wait_condition(
                lambda: info.id in self._approvals or (self._v2 and self._cancel is not None), timeout=timeout)
            if info.id in self._approvals:
                ap = self._approvals.pop(info.id)
            else:   # la campaña se canceló mientras esperaba
                c = self._cancel
                ap = Approval(gate_id=info.id, approved=False, by=CANCELLED_BY,
                              notes=f"Campaña cancelada por {c.by}: {c.reason}" if c else "Campaña cancelada")
        except TimeoutError:
            ap = Approval(gate_id=info.id, approved=False, notes="timeout sin respuesta", by="system")
        finally:
            self._pending.discard(info.id)
        info.status = ("approved" if ap.approved else "timeout" if ap.by == "system"
                       else "cancelled" if ap.by == CANCELLED_BY else "rejected")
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
        self._retry_notes: dict[str, str] = {}
        self._status = StatusView(stage="init")

    @workflow.signal
    def approve(self, a: Approval) -> None:
        self._receive(a)

    @workflow.signal
    def control(self, c: Control) -> None:
        self._apply_control(c)

    @workflow.query
    def status(self) -> StatusView:
        self._status.pending_gates = sorted(self._pending)
        return self._status

    @workflow.query
    def gates(self) -> list[GateInfo]:
        return self._gates_view()

    async def _exec_safe(self, inp: DeliverableInput, task_id: str, results: dict[str, TaskResult],
                         feedback: str = "") -> TaskResult:
        """Como _exec, pero un agente que agota sus reintentos no tumba el entregable: es un FAILED
        que una persona puede reintentar, saltar o abortar."""
        task = next(t for t in inp.graph.tasks if t.id == task_id)
        try:
            return await self._exec(inp, task_id, results, feedback)
        except ActivityError as e:
            if isinstance(e.cause, asyncio.CancelledError) or self._cancel is not None:
                raise
            self._status.tasks[task_id] = TaskStatus.FAILED
            return TaskResult(task_id=task_id, role=task.role, status=TaskStatus.FAILED,
                              summary=f"El agente falló tras sus reintentos: {e.cause or e}")

    async def _failure_gate(self, inp: DeliverableInput, res: TaskResult) -> str:
        """retry | skip | abort. Sin gates humanos (brief), un fallo aborta como antes."""
        if not inp.brief.require_human_gates:
            return "abort"
        task = next(t for t in inp.graph.tasks if t.id == res.task_id)
        dependents = [t.id for t in inp.graph.tasks if res.task_id in t.depends_on]
        n = self._gate_seq.get(f"fail:{task.id}", 0)
        self._gate_seq[f"fail:{task.id}"] = n + 1
        ap = await self._wait_gate(GateInfo(
            id=f"{workflow.info().workflow_id}:{task.id}:fail{n}", kind=GateKind.TASK_FAILED,
            title=f"Falló {task.role}: {task.objective}"[:160], campaign_id=inp.campaign_id,
            video_id=inp.deliverable.video_id, deliverable_id=inp.deliverable.id, task_id=task.id,
            role=str(task.role), review_in="web",
            payload={**res.model_dump(mode="json"), "can_skip": not dependents, "dependents": dependents},
            acceptance_criteria=list(task.acceptance_criteria)))
        action = ap.action or ("retry" if ap.approved else "abort")
        if action == "retry" and ap.notes.strip():
            self._retry_notes[task.id] = ap.notes.strip()
        if action == "skip" and dependents:
            action = "abort"        # saltarla dejaría sin entrada a las que dependen de ella
        return action

    async def _run_graph(self, inp: DeliverableInput, results: dict[str, TaskResult]) -> str:
        """Planificador por tareas listas: cada tarea arranca en cuanto terminan sus dependencias (no por
        oleadas). Devuelve "done" | "failed" | "rejected" | "cancelled" | "budget"."""
        done: set[str] = set()
        running: dict[str, asyncio.Task[TaskResult]] = {}
        failed: list[TaskResult] = []
        # Con EAGER_FAILURE el gate de un fallo corre a la vez que las ramas independientes, que siguen
        # avanzando (antes: se esperaba a que terminase todo lo que estaba en marcha y no arrancaba nada nuevo).
        eager = workflow.patched(EAGER_FAILURE)
        gating: dict[str, asyncio.Task[str]] = {}
        gated: dict[str, TaskResult] = {}
        budget = inp.budget_usd
        outcome = ""
        while True:
            if not await self._hold():
                outcome = "cancelled"
            if eager and not outcome:
                while failed:
                    res = failed.pop(0)
                    gated[res.task_id] = res
                    gating[res.task_id] = asyncio.create_task(self._failure_gate(inp, res))
            if not outcome and (eager or not failed):
                for spec in dag.ready(inp.graph, done, set(running)):
                    if budget and self._status.cost_usd >= budget:
                        if running:
                            break                      # primero que terminen las que están en marcha
                        ap = await self._wait_gate(GateInfo(
                            id=f"{workflow.info().workflow_id}:budget:{self._gate_seq.get('budget', 0)}",
                            kind=GateKind.BUDGET, title=f"Presupuesto agotado: {inp.deliverable.name}"[:160],
                            campaign_id=inp.campaign_id, video_id=inp.deliverable.video_id,
                            deliverable_id=inp.deliverable.id, review_in="web",
                            payload={"spent_usd": round(self._status.cost_usd, 4), "budget_usd": budget,
                                     "extend_by_usd": inp.budget_usd,
                                     "pending_tasks": sorted(set(self._status.tasks) - done)}))
                        self._gate_seq["budget"] = self._gate_seq.get("budget", 0) + 1
                        if not ap.approved:
                            outcome = "cancelled" if ap.by == CANCELLED_BY else "budget"
                            break
                        budget += inp.budget_usd
                        self._status.budget_usd = budget
                    running[spec.id] = asyncio.create_task(self._exec_safe(inp, spec.id, results))
            if outcome == "cancelled":
                for t in running.values():
                    t.cancel()
            if eager and not running and (outcome or not gating):
                if outcome:
                    for gid, gtask in gating.items():   # gates de otras ramas que ya no deciden nada
                        gtask.cancel()
                        for g in self._gates.values():
                            if g.task_id == gid and g.status == "pending":
                                g.status, g.notes = "cancelled", f"El entregable terminó ({outcome})"
                                self._pending.discard(g.id)
                    return outcome
                return "done" if len(done) == len(inp.graph.tasks) else "failed"
            if not eager and not running:
                if outcome:
                    return outcome
                if failed:
                    res = failed.pop(0)
                    action = await self._failure_gate(inp, res)
                    if action == "retry":
                        feedback = ""
                        notes = self._retry_notes.pop(res.task_id, "")
                        if notes and workflow.patched(RETRY_NOTES):
                            # el agente retoma su conversación (session_id del intento fallido) con la decisión
                            feedback = (f"Feedback humano al reintentar (tu intento anterior terminó así: "
                                        f"{res.summary[:1500]}): {notes}")
                            if res.session_id:
                                results[res.task_id] = res
                        running[res.task_id] = asyncio.create_task(
                            self._exec_safe(inp, res.task_id, results, feedback))
                        continue
                    if action == "skip":
                        res.status = TaskStatus.SKIPPED
                        self._status.tasks[res.task_id] = TaskStatus.SKIPPED
                        results[res.task_id] = res
                        done.add(res.task_id)
                        continue
                    return "cancelled" if self._cancel is not None else "failed"
                return "done" if len(done) == len(inp.graph.tasks) else "failed"
            finished, _ = await workflow.wait([*running.values(), *gating.values()],
                                              return_when=asyncio.FIRST_COMPLETED)
            for tid, gtask in list(gating.items()):
                if gtask not in finished:
                    continue
                del gating[tid]
                res = gated.pop(tid)
                action = gtask.result()
                if outcome:                              # ya se abortó o canceló por otra vía
                    continue
                if action == "retry":
                    feedback = ""
                    notes = self._retry_notes.pop(tid, "")
                    if notes:
                        feedback = (f"Feedback humano al reintentar (tu intento anterior terminó así: "
                                    f"{res.summary[:1500]}): {notes}")
                        if res.session_id:
                            results[tid] = res
                    running[tid] = asyncio.create_task(self._exec_safe(inp, tid, results, feedback))
                elif action == "skip":
                    res.status = TaskStatus.SKIPPED
                    self._status.tasks[tid] = TaskStatus.SKIPPED
                    results[tid] = res
                    done.add(tid)
                else:                                    # abort: no arranca nada más; lo que corre termina
                    outcome = "cancelled" if self._cancel is not None else "failed"
            for tid, task in list(running.items()):
                if task not in finished:
                    continue
                del running[tid]
                try:
                    res = task.result()
                except (asyncio.CancelledError, ActivityError):
                    outcome = "cancelled"
                    continue
                if res.status == TaskStatus.DONE:
                    results[tid] = res
                    done.add(tid)
                elif res.status == TaskStatus.FAILED:
                    failed.append(res)
                else:                                   # REJECTED: lo decidió una persona (o caducó)
                    results[tid] = res
                    outcome = outcome or ("cancelled" if self._cancel is not None else "rejected")

    async def _exec(self, inp: DeliverableInput, task_id: str, results: dict[str, TaskResult],
                    feedback: str = "") -> TaskResult:
        task = next(t for t in inp.graph.tasks if t.id == task_id)
        upstream = [results[d] for d in task.depends_on if d in results]
        gated = task.human_gate and inp.brief.require_human_gates
        res: TaskResult | None = None
        # Revisión (QA o rechazo humano): el agente continúa su conversación anterior (ADR-0007)
        prior = results.get(task_id)
        session = (prior.session_id or "") if feedback and prior else ""
        for rev in range(MAX_REVISIONS + 1):
            self._status.tasks[task_id] = TaskStatus.RUNNING
            res = await workflow.execute_activity(
                acts.run_task,
                acts.TaskInput(campaign_id=inp.campaign_id, branch=inp.branch, brief=inp.brief, plan=inp.plan,
                               deliverable=inp.deliverable, task=task, upstream=upstream, video=inp.video,
                               silver_assets=inp.silver_assets, feedback=feedback, resume_session=session),
                task_queue=queue_for_role(task.role),
                start_to_close_timeout=timedelta(hours=2),
                heartbeat_timeout=AGENT_HEARTBEAT,
                retry_policy=RetryPolicy(maximum_attempts=task.max_retries + 1,
                                         initial_interval=timedelta(seconds=15)),
            )
            self._add_cost(str(task.role), res.cost_usd)
            session = res.session_id or ""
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
            if ap.by in ("system", CANCELLED_BY):   # caducó o se canceló: no se rehace el trabajo
                res.status = TaskStatus.REJECTED
                break
            feedback = f"Feedback humano: {ap.notes}"
            if rev == MAX_REVISIONS:
                res.status = TaskStatus.REJECTED
        assert res is not None
        self._status.tasks[task_id] = res.status
        return res

    async def _resolve_session(self, inp: DeliverableInput, results: dict[str, TaskResult]) -> None:
        """ADR-0010. La estación prepara el proyecto; la persona trabaja con el agente interactive-finisher y aprueba;
        se renderiza el intermedio en Resolve y el master sale de él con render.master (ffmpeg: misma medida,
        mismo perfil, grafismo como capa). Estación apagada, «Seguir sin Resolve» o caducidad: se queda el master
        ffmpeg, que ya existe. Nada de esto tumba el entregable."""
        d = inp.deliverable
        wid = workflow.info().workflow_id
        self._set_stage("resolve_session")
        rinp = ResolveSessionInput(campaign_id=inp.campaign_id, branch=inp.branch, deliverable=d,
                                   results=list(results.values()))
        opts = {"task_queue": RESOLVE_JOBS_QUEUE, "schedule_to_start_timeout": timedelta(minutes=30),
                "heartbeat_timeout": timedelta(minutes=10), "retry_policy": RetryPolicy(maximum_attempts=2)}

        def note(text: str) -> None:
            r = results.get("resolve-session")
            results["resolve-session"] = TaskResult(
                task_id="resolve-session", role=Role.FINISHING_EDITOR, status=TaskStatus.SKIPPED,
                summary=f"{r.summary}\n{text}" if r else text)
        try:
            session = await workflow.execute_activity("prepare_resolve_session", rinp, result_type=ResolveSession,
                                                      start_to_close_timeout=timedelta(hours=1), **opts)
        except ActivityError as e:
            note(f"Sin sesión en Resolve (la estación no la preparó: {e.cause or e}); se usa el master ffmpeg.")
            return
        problems: list[str] = []
        for rev in range(1, MAX_REVISIONS + 2):
            expires = workflow.now() + RESOLVE_SESSION_TTL
            ap = await self._wait_gate(GateInfo(
                id=f"{wid}:resolve-session:{rev}", kind=GateKind.RESOLVE_SESSION,
                title=f"Sesión en Resolve: {d.name}"[:160], campaign_id=inp.campaign_id, video_id=d.video_id,
                deliverable_id=d.id, role="interactive-finisher", review_in="web",
                payload={"project": session.project, "timeline": session.timeline,
                         "size": [session.width, session.height], "fps": session.fps,
                         "command": f"make resolve-session CAMPAIGN={inp.campaign_id} DELIVERABLE={d.id}",
                         "expires_at": expires.isoformat(), "notes": session.notes, "problems": problems,
                         "master_ffmpeg": session.master_path}), timeout=RESOLVE_SESSION_TTL)
            if not ap.approved:
                note("Sin sesión en Resolve " + ("(caducó)" if ap.by == "system" else f"({ap.by}: seguir sin Resolve)")
                     + "; se usa el master ffmpeg.")
                return
            try:
                inter = await workflow.execute_activity(
                    "render_resolve_session", rinp.model_copy(update={"session": session, "revision": rev}),
                    result_type=TaskResult, start_to_close_timeout=timedelta(hours=3), **opts)
                out_path = next_master_path(session.master_path,
                                            f"silver/{inp.campaign_id}/{d.video_id}/{d.id}")
                master = await workflow.execute_activity(
                    "render_master_ffmpeg",
                    CapabilityJob(id=f"{wid}-resolve-master-{rev}", capability="render.master", provider="ffmpeg",
                                  campaign_id=inp.campaign_id, branch=inp.branch, requested_by="resolve-session",
                                  params={"base_path": inter.outputs[0].path, "overlays": session.overlays,
                                          "platform": d.platform, "out_path": out_path}),
                    result_type=CapabilityResult, task_queue=MEDIA_QUEUE,
                    schedule_to_start_timeout=timedelta(minutes=30), start_to_close_timeout=timedelta(hours=2),
                    heartbeat_timeout=timedelta(minutes=10), retry_policy=RetryPolicy(maximum_attempts=2))
            except ActivityError as e:
                problems = [f"No se pudo renderizar: {e.cause or e}"]
                continue
            problems = list(master.detail.get("problems") or [])
            if not problems:
                results["resolve-session"] = TaskResult(
                    task_id="resolve-session", role=Role.FINISHING_EDITOR, status=TaskStatus.DONE,
                    summary=f"Master desde la sesión en Resolve (revisión {rev}): {out_path}",
                    outputs=[*inter.outputs, *master.outputs])
                return
        note("La sesión en Resolve no produjo un master que cumpla tras varias revisiones: "
             + "; ".join(problems) + ". Se usa el master ffmpeg.")

    @workflow.run
    async def run(self, inp: DeliverableInput) -> DeliverableOutcome:
        self._sa, self._review = inp.search_attributes, inp.review
        self._status.title = inp.deliverable.name
        self._status.video_id = inp.deliverable.video_id
        self._status.deliverable = inp.deliverable.model_dump(mode="json")
        self._status.graph = inp.graph.model_dump(mode="json")
        self._status.tasks = {t.id: TaskStatus.PENDING for t in inp.graph.tasks}
        self._v2 = workflow.patched(V2)
        if self._v2 and inp.control:
            self._apply_control(inp.control)
        self._status.budget_usd = inp.budget_usd
        self._set_stage("producing")
        results: dict[str, TaskResult] = {}

        def outcome(qa: QAReport | None) -> DeliverableOutcome:
            return DeliverableOutcome(deliverable_id=inp.deliverable.id, video_id=inp.deliverable.video_id, qa=qa,
                                      results=list(results.values()), cost_usd=self._status.cost_usd,
                                      cost_by_role=dict(self._status.cost_by_role))

        if self._v2:
            end = await self._run_graph(inp, results)
            if end != "done":
                self._set_stage(end)
                return outcome(None)
            if inp.deliverable.resolve_session and workflow.patched(RESOLVE_SESSION):
                await self._resolve_session(inp, results)
        else:
            # Camino original (campañas anteriores a ADR-0007): ejecución por oleadas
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
                start_to_close_timeout=timedelta(minutes=30), heartbeat_timeout=AGENT_HEARTBEAT,
                retry_policy=AGENT_RETRY,
            )
            self._status.qa = qa.model_dump(mode="json")
            if qa.passed or loop == MAX_QA_LOOPS:
                break
            fb = "QA bloqueante:\n" + "\n".join(qa.blocking_issues)
            targets = dag.leaves(inp.graph)
            if self._v2:
                if not await self._hold():
                    self._set_stage("cancelled")
                    return outcome(None)
                # QA dirigido: solo las tareas que el QA señala (y existen y no se saltaron)
                named = [t for t in inp.graph.tasks if t.id in set(qa.retry_tasks)
                         and self._status.tasks.get(t.id) != TaskStatus.SKIPPED]
                targets = named or targets
            fixes = await asyncio.gather(*(self._exec(inp, t.id, results, feedback=fb) for t in targets))
            for r in fixes:
                results[r.task_id] = r

        if qa and qa.passed and workflow.patched(PUBLISH_PACKAGE):
            # Paquete de publicación determinista: el LLM no lo puede quitar. Si falla, el entregable sigue
            # (el master ya pasó QA) y el resumen lo dice.
            self._set_stage("packaging")
            try:
                pkg = await workflow.execute_activity(
                    "package_deliverable",
                    PackageInput(campaign_id=inp.campaign_id, branch=inp.branch, deliverable=inp.deliverable,
                                 results=list(results.values())),
                    result_type=TaskResult, task_queue=MEDIA_QUEUE,
                    schedule_to_start_timeout=timedelta(minutes=30), start_to_close_timeout=timedelta(hours=2),
                    heartbeat_timeout=timedelta(minutes=30), retry_policy=RetryPolicy(maximum_attempts=2))
            except ActivityError as e:
                pkg = TaskResult(task_id="publish-package", role=Role.FINISHING_EDITOR, status=TaskStatus.FAILED,
                                 summary=f"No se pudo preparar el paquete de publicación: {e.cause or e}")
            results[pkg.task_id] = pkg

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

    @workflow.signal
    async def control(self, c: Control) -> None:
        """Pausar, reanudar o cancelar la campaña: se aplica aquí y en cada entregable ya lanzado."""
        self._apply_control(c)
        if not self._v2:
            return
        for child in list(self._status.children):
            try:
                await workflow.get_external_workflow_handle(child).signal("control", c)
            except Exception as e:  # noqa: BLE001 - un hijo ya terminado no impide controlar al resto
                workflow.logger.info("control %s -> %s: %s", c.action, child, e)

    async def _transcribe(self, brief: Brief, cid: str, branch: str, silver: list[AssetRef]) -> list[AssetRef]:
        """Transcripción con tiempos por palabra y cortes de plano de cada vídeo enriquecido, en paralelo y en
        studio-media (capacidad media.transcribe), antes del plan: el plan creativo y el montaje ya los tienen y
        el productor no tiene que planificar una tarea para ello. Uno que falle no para la campaña."""
        lang = {a.path: v.language or brief.language for v in brief.effective_videos() for a in v.source_assets}
        _, activity_name, queue = resolve_capability("media.transcribe")
        proxies = [a for a in silver if a.kind == "video" and a.path.endswith("/proxy.mp4")]
        jobs = [CapabilityJob(id=f"{cid}-transcribe-{n}", capability="media.transcribe", campaign_id=cid,
                              branch=branch, requested_by="data-wrangler",
                              params={"asset_path": p.path, "out_dir": p.path.rsplit("/", 1)[0],
                                      "original": str(p.meta.get("source", "")),
                                      "language": lang.get(str(p.meta.get("source", "")), brief.language),
                                      "vocabulary": list(brief.vocabulary),
                                      "brand": {"id": brief.brand, "version": brief.brand_version}})
                for n, p in enumerate(proxies)]
        results = await asyncio.gather(*(workflow.execute_activity(
            activity_name, j, result_type=CapabilityResult, task_queue=queue,
            schedule_to_start_timeout=timedelta(minutes=30), start_to_close_timeout=timedelta(hours=2),
            retry_policy=RetryPolicy(maximum_attempts=2)) for j in jobs), return_exceptions=True)
        out: list[AssetRef] = []
        for job, r in zip(jobs, results, strict=True):
            if isinstance(r, BaseException):
                workflow.logger.warning("transcripción de %s: %s", job.params["asset_path"], r)
            else:
                out += r.outputs
        sentences = [a for a in out if a.path.endswith("/sentences.json")]
        if sentences and workflow.patched(ENRICH_SEMANTICS):
            # Lo que dice cada vídeo, estructurado una vez: capítulos, términos, grafía, ganchos y CTA hablado
            _, sem_activity, sem_queue = resolve_capability("text.semantics")
            sem = await asyncio.gather(*(workflow.execute_activity(
                sem_activity, CapabilityJob(id=f"{cid}-semantics-{n}", capability="text.semantics", campaign_id=cid,
                                            branch=branch, requested_by="data-wrangler",
                                            params={"sentences_path": a.path, "vocabulary": list(brief.vocabulary)}),
                result_type=CapabilityResult, task_queue=sem_queue, start_to_close_timeout=timedelta(minutes=20),
                heartbeat_timeout=AGENT_HEARTBEAT, retry_policy=RetryPolicy(maximum_attempts=2))
                for n, a in enumerate(sentences)), return_exceptions=True)
            for a, r in zip(sentences, sem, strict=True):
                if isinstance(r, BaseException):
                    workflow.logger.warning("semántica de %s: %s", a.path, r)
                else:
                    out += r.outputs
        return out

    @workflow.query
    def status(self) -> StatusView:
        self._status.pending_gates = sorted(self._pending)
        return self._status

    @workflow.query
    def gates(self) -> list[GateInfo]:
        return self._gates_view()

    def _stopped(self) -> dict:
        self._set_stage("cancelled")
        c = self._cancel
        return {"campaign": workflow.info().workflow_id, "promoted": False, "cancelled": True,
                "notes": f"Cancelada por {c.by}: {c.reason}" if c else "Cancelada",
                "cost_usd": self._status.cost_usd}

    @workflow.run
    async def run(self, brief: Brief) -> dict:
        cid = workflow.info().workflow_id
        self._v2 = workflow.patched(V2)
        if self._v2:
            self._status.budget_usd = brief.max_budget_usd
        opts = dict(start_to_close_timeout=timedelta(hours=1), retry_policy=AGENT_RETRY)
        # Activities con agente: laten (run_role) y así un agente colgado se detecta en minutos, no en 1 h
        agent_opts = dict(opts, heartbeat_timeout=AGENT_HEARTBEAT)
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

        if not await self._hold():
            return self._stopped()
        self._set_stage("silver")
        silver = await workflow.execute_activity(
            acts.enrich_to_silver, args=[cid, branch, brief.all_source_assets()],
            task_queue=queue_for_role("data-wrangler"),
            start_to_close_timeout=timedelta(hours=6), heartbeat_timeout=timedelta(minutes=15),
            retry_policy=AGENT_RETRY)
        if workflow.patched(ENRICH_TRANSCRIBE):
            silver = [*silver, *await self._transcribe(brief, cid, branch, silver)]

        # --- Dirección: plan creativo con gate humano y bucle de revisión
        if not await self._hold():
            return self._stopped()
        self._set_stage("creative_plan")
        notes = ""
        plan_ok = not brief.require_human_gates
        for rev in range(MAX_REVISIONS):
            b = brief if not notes else brief.model_copy(update={"constraints": brief.constraints + [notes]})
            plan = await workflow.execute_activity(acts.plan_creative, args=[b, silver],
                                                   task_queue=queue_for_role("creative-director"), **agent_opts)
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
        if not await self._hold():
            return self._stopped()
        self._set_stage("production_plan")
        prod = await workflow.execute_activity(acts.plan_production, args=[brief, plan],
                                               task_queue=queue_for_role("producer"), **agent_opts)

        # --- Fan-out: un child workflow por entregable (vídeo × plataforma)
        if not await self._hold():
            return self._stopped()
        self._set_stage("producing")
        first_video = next(iter(videos))
        specs = {d.id: (d if d.video_id in videos else d.model_copy(update={"video_id": first_video}))
                 for d in plan.deliverables}
        handles = []
        # Presupuesto: cada entregable recibe una parte igual de lo que queda tras la planificación
        share = 0.0
        if self._v2 and brief.max_budget_usd and prod.graphs:
            share = max(brief.max_budget_usd - self._status.cost_usd, 0.0) / len(prod.graphs)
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
                                 search_attributes=self._sa, budget_usd=share,
                                 control=(self._cancel or (Control(action="pause") if self._paused else None))
                                 if self._v2 else None),
                id=child_id, search_attributes=sa,
            ))
        outcomes: list[DeliverableOutcome] = list(await asyncio.gather(*handles))
        self._status.cost_usd = sum(o.cost_usd for o in outcomes)
        for o in outcomes:
            for role, usd in o.cost_by_role.items():
                self._status.cost_by_role[role] = self._status.cost_by_role.get(role, 0.0) + usd

        if self._v2 and self._cancel is not None:
            return self._stopped()
        approved = [o for o in outcomes if o.qa and o.qa.passed]
        failed = [o.deliverable_id for o in outcomes if o not in approved]
        if not approved:
            # Ningún entregable llegó a QA aprobado (fallo, aborto o rechazo): la campaña no está "done".
            # Sin comandos nuevos respecto al camino anterior (no había nada que promover): replay seguro.
            self._set_stage("failed")
            return {"campaign": cid, "promoted": False, "delivered": [], "failed": failed}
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

        if not await self._hold():
            return self._stopped()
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
