"""Robustez de la orquestación (ADR-0007): latido de los agentes, planificador por tareas listas,
guardrails, QA que señala culpables, presupuesto, pausa/cancelación y eventos AG-UI."""

import asyncio

import pytest
from temporalio.testing import ActivityEnvironment

from studio.agents import runtime


class _FakeResult:
    """Lo mínimo de ResultMessage que usa run_role."""

    is_error = False
    total_cost_usd = 0.01
    num_turns = 1
    result = "hecho"
    structured_output = None
    session_id = "s1"
    subtype = "success"
    errors = None


def _patch_agent(monkeypatch, gen):
    monkeypatch.setattr(runtime, "query", gen)
    monkeypatch.setattr(runtime, "ResultMessage", _FakeResult)
    monkeypatch.setattr(runtime, "get_role", lambda name: type("R", (), {"name": name})())
    monkeypatch.setattr(runtime, "build_options", lambda *a, **k: None)
    monkeypatch.setattr(runtime, "HEARTBEAT_EVERY_S", 0.01)


async def test_agent_heartbeats_while_running(monkeypatch):
    async def slow(prompt, options):
        for _ in range(5):
            await asyncio.sleep(0.02)
            yield object()
        yield _FakeResult()

    _patch_agent(monkeypatch, slow)
    env = ActivityEnvironment()
    beats: list = []
    env.on_heartbeat = lambda *d: beats.append(d)
    out, res = await env.run(runtime.run_role, "story-editor", "tarea")
    assert out == "hecho" and res.session_id == "s1"
    assert len(beats) >= 3                       # latió mientras trabajaba
    assert beats[-1][0]["messages"] >= 1


async def test_cancellation_closes_the_agent(monkeypatch):
    closed = asyncio.Event()

    async def forever(prompt, options):
        try:
            while True:
                await asyncio.sleep(0.01)
                yield object()
        finally:
            closed.set()                          # el CLI del agente se cierra, no queda huérfano

    _patch_agent(monkeypatch, forever)
    env = ActivityEnvironment()

    async def cancel_soon():
        await asyncio.sleep(0.1)
        env.cancel()

    canceller = asyncio.create_task(cancel_soon())
    with pytest.raises(asyncio.CancelledError):
        await env.run(runtime.run_role, "story-editor", "tarea")
    await canceller
    assert closed.is_set()


async def test_no_heartbeat_outside_activities(monkeypatch):
    async def quick(prompt, options):
        yield _FakeResult()

    _patch_agent(monkeypatch, quick)
    out, _ = await runtime.run_role("story-editor", "tarea")   # fuera de Temporal no hay latido
    assert out == "hecho"


# ===================================================================== workflows (Temporal time-skipping)
import time  # noqa: E402
import uuid  # noqa: E402

from temporalio import activity  # noqa: E402
from temporalio.contrib.pydantic import pydantic_data_converter  # noqa: E402
from temporalio.testing import WorkflowEnvironment  # noqa: E402
from temporalio.worker import Worker  # noqa: E402

from studio.models import (  # noqa: E402
    Approval,
    AssetRef,
    Brief,
    CapabilityJob,
    CapabilityResult,
    Control,
    CreativePlan,
    DeliverableSpec,
    PackageInput,
    QAReport,
    ResolveSession,
    ResolveSessionInput,
    Role,
    TaskGraph,
    TaskResult,
    TaskSpec,
    TaskStatus,
)
from studio.orchestrator import activities as real  # noqa: E402
from studio.orchestrator.workflows import DeliverableInput, DeliverableWorkflow  # noqa: E402

QUEUES = ["studio-agents", "studio-media", "resolve-edge"]
log: list[tuple[str, str, float]] = []        # (evento, tarea, instante)
behaviour: dict[str, list[str]] = {}          # tarea -> resultados por intento: ok | fail | raise | slow
qa_plan: list[QAReport] = []


@activity.defn(name="run_task")
async def fake_run(i: real.TaskInput) -> TaskResult:
    tid = i.task.id
    plan = behaviour.get(tid, [])
    what = plan.pop(0) if plan else "ok"
    log.append(("start", tid, time.monotonic()))
    if what == "slow":
        await asyncio.sleep(1.0)
    log.append(("end", tid, time.monotonic()))
    if what == "raise":
        raise ValueError(f"{tid} revienta")
    status = TaskStatus.FAILED if what == "fail" else TaskStatus.DONE
    return TaskResult(task_id=tid, role=i.task.role, status=status, summary=what, cost_usd=0.1)


@activity.defn(name="qa_deliverable")
async def fake_qa(i: real.QAInput) -> QAReport:
    if qa_plan:
        return qa_plan.pop(0)
    return QAReport(deliverable_id=i.deliverable.id, passed=True, checks=[])


packaged: list[str] = []


@activity.defn(name="package_deliverable")
async def fake_package(i: PackageInput) -> TaskResult:
    packaged.append(i.deliverable.id)
    ref = AssetRef(layer="silver", path="silver/cmp-x/v1/d1/publish/publish.json", kind="json")
    return TaskResult(task_id="publish-package", role=Role.FINISHING_EDITOR, status=TaskStatus.DONE,
                      summary="paquete", outputs=[ref])


def _inp(tasks: list[TaskSpec], *, gates: bool = True, budget: float = 0.0,
         control: Control | None = None) -> DeliverableInput:
    brief = Brief(title="t", objective="o", require_human_gates=gates)
    d = DeliverableSpec(id="d1", video_id="v1", name="tt", platform="tiktok", duration_s=30, aspect="9:16")
    plan = CreativePlan(brief_id=brief.id, concept="c", key_message="m", look_and_feel="l",
                        sound_direction="s", deliverables=[d])
    return DeliverableInput(campaign_id="cmp-x", branch="campaign-cmp-x", brief=brief, plan=plan, deliverable=d,
                            graph=TaskGraph(deliverable_id="d1", tasks=tasks), budget_usd=budget, control=control)


def T(tid: str, *deps: str, retries: int = 0) -> TaskSpec:  # noqa: N802
    return TaskSpec(id=tid, role=Role.SOCIAL_STRATEGIST, objective=tid, depends_on=list(deps), max_retries=retries)


async def _run(inp: DeliverableInput, decide=None, on_start=None):
    """Lanza el entregable y responde a sus gates con `decide(gate) -> Approval | None`."""
    from studio.orchestrator.worker import _warm_config

    _warm_config()      # como el worker real: la config se lee fuera del sandbox del workflow
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=[fake_run, fake_qa, fake_package],
                          workflows=[DeliverableWorkflow]) for q in QUEUES]
        async with workers[0], workers[1], workers[2]:
            h = await env.client.start_workflow(DeliverableWorkflow.run, inp, id=f"cmp-x--v1--{uuid.uuid4().hex[:6]}",
                                                task_queue="studio-agents")
            if on_start:
                await on_start(h)

            async def answer() -> None:
                seen: set[str] = set()
                while True:
                    for g in await h.query(DeliverableWorkflow.gates):
                        if g.status == "pending" and g.id not in seen and decide:
                            ap = decide(g)
                            if ap:
                                seen.add(g.id)
                                await h.signal(DeliverableWorkflow.approve, ap)
                    await asyncio.sleep(0.05)

            bot = asyncio.create_task(answer())
            with env.auto_time_skipping_disabled():
                out = await asyncio.wait_for(h.result(), 60)
            bot.cancel()
            st = await h.query(DeliverableWorkflow.status)
            gates = await h.query(DeliverableWorkflow.gates)
    return out, st, gates


@pytest.fixture(autouse=True)
def _reset():
    log.clear()
    behaviour.clear()
    qa_plan.clear()
    packaged.clear()


async def test_ready_scheduler_does_not_wait_for_the_slow_wave():
    # a -> b ; c es lenta y está en la oleada de a. Con oleadas, b esperaría a c.
    behaviour["c"] = ["slow"]
    out, st, _ = await _run(_inp([T("a"), T("b", "a"), T("c")], gates=False))
    start_b = next(t for e, k, t in log if e == "start" and k == "b")
    end_c = next(t for e, k, t in log if e == "end" and k == "c")
    assert start_b < end_c, log
    assert st.stage == "qa_passed" and out.qa and out.qa.passed


async def test_failed_task_gate_retry():
    behaviour["b"] = ["fail", "ok"]
    out, st, gates = await _run(_inp([T("a"), T("b", "a")]),
                                decide=lambda g: Approval(gate_id=g.id, approved=True, action="retry"))
    assert [g.kind for g in gates] == ["task-failed"] and gates[0].payload["can_skip"] is True
    assert st.stage == "qa_passed" and st.tasks["b"] == "done"


async def test_failed_leaf_can_be_skipped_but_not_a_dependency():
    behaviour["b"] = ["fail"]
    out, st, _ = await _run(_inp([T("a"), T("b"), T("c", "a")]),
                            decide=lambda g: Approval(gate_id=g.id, approved=True, action="skip"))
    assert st.stage == "qa_passed" and st.tasks["b"] == "skipped"

    behaviour["a"] = ["fail"]           # a tiene dependientes: "saltar" se convierte en abortar
    out, st, gates = await _run(_inp([T("a"), T("c", "a")]),
                                decide=lambda g: Approval(gate_id=g.id, approved=True, action="skip"))
    assert gates[0].payload["can_skip"] is False and st.stage == "failed" and out.qa is None


async def test_agent_exception_becomes_a_failure_gate_not_a_crash():
    behaviour["a"] = ["raise", "ok"]
    out, st, gates = await _run(_inp([T("a")]),
                                decide=lambda g: Approval(gate_id=g.id, approved=True, action="retry"))
    assert gates[0].kind == "task-failed" and "revienta" in gates[0].payload["summary"]
    assert st.stage == "qa_passed"


async def test_budget_gate_stops_the_deliverable():
    out, st, gates = await _run(_inp([T("a"), T("b", "a"), T("c", "b")], budget=0.15),
                                decide=lambda g: Approval(gate_id=g.id, approved=False, notes="basta"))
    assert [g.kind for g in gates] == ["budget"] and st.stage == "budget"
    assert [k for e, k, _ in log if e == "start"] == ["a", "b"]      # c no llegó a lanzarse


async def test_budget_gate_extends():
    out, st, gates = await _run(_inp([T("a"), T("b", "a"), T("c", "b")], budget=0.15),
                                decide=lambda g: Approval(gate_id=g.id, approved=True))
    assert st.stage == "qa_passed" and st.budget_usd == pytest.approx(0.3)


async def test_pause_then_resume_and_cancel():
    async def resume_later(h):
        await asyncio.sleep(0.3)
        assert not [e for e in log if e[0] == "start"]                 # en pausa no se lanza nada
        await h.signal(DeliverableWorkflow.control, Control(action="resume"))

    out, st, _ = await _run(_inp([T("a")], gates=False, control=Control(action="pause")), on_start=resume_later)
    assert st.stage == "qa_passed"

    log.clear()

    async def cancel(h):
        await asyncio.sleep(0.2)
        await h.signal(DeliverableWorkflow.control, Control(action="cancel", by="Ana", reason="cambio de brief"))

    out, st, _ = await _run(_inp([T("a")], gates=False, control=Control(action="pause")), on_start=cancel)
    assert st.stage == "cancelled" and st.cancelled and not [e for e in log if e[0] == "start"]


async def test_qa_retries_only_the_named_tasks():
    qa_plan.append(QAReport(deliverable_id="d1", passed=False, checks=[], blocking_issues=["copy flojo"],
                            retry_tasks=["a"]))
    out, st, _ = await _run(_inp([T("a"), T("b")], gates=False))
    starts = [k for e, k, _ in log if e == "start"]
    assert sorted(starts) == ["a", "a", "b"] and st.stage == "qa_passed"


async def test_campaigns_started_before_v2_replay_with_the_new_code():
    """Un historial grabado con el código anterior (main antes de ADR-0007) se reproduce sin no-determinismo."""
    import importlib.util
    from pathlib import Path

    from temporalio.worker import Replayer

    from studio.orchestrator.worker import _warm_config

    _warm_config()
    import sys

    fixtures = str(Path(__file__).parent / "fixtures")
    if fixtures not in sys.path:    # el sandbox del worker vuelve a importar el módulo por nombre
        sys.path.insert(0, fixtures)
    old = importlib.import_module("workflows_pre_v2")

    behaviour["b"] = ["slow"]
    inp = _inp([T("a"), T("b"), T("c", "a")], gates=False)
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=[fake_run, fake_qa, fake_package],
                          workflows=[old.DeliverableWorkflow]) for q in QUEUES]
        async with workers[0], workers[1], workers[2]:
            h = await env.client.start_workflow(old.DeliverableWorkflow.run, old.DeliverableInput(**inp.model_dump()),
                                                id=f"cmp-x--v1--{uuid.uuid4().hex[:6]}", task_queue="studio-agents")
            with env.auto_time_skipping_disabled():
                await asyncio.wait_for(h.result(), 60)
            history = await h.fetch_history()

    replayer = Replayer(workflows=[DeliverableWorkflow], data_converter=pydantic_data_converter)
    await replayer.replay_workflow(history)      # lanza NondeterminismError si el camino viejo cambió


# ===================================================================== eventos persistidos (Postgres)
def _pg_url() -> str | None:
    import os

    import psycopg

    url = os.environ.get("STUDIO_TEST_DATABASE_URL", "postgresql://studio:studio@localhost:5432/studio")
    try:
        psycopg.connect(url, connect_timeout=2).close()
        return url
    except Exception:  # noqa: BLE001
        return None


@pytest.fixture
def pg_schema(monkeypatch):
    """Esquema temporal en la Postgres local (la del clúster kind); se salta sin Postgres."""
    import psycopg

    url = _pg_url()
    if not url:
        pytest.skip("Sin Postgres local (pon STUDIO_TEST_DATABASE_URL)")
    name = f"t_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {name}")
    scoped = f"{url}{'&' if '?' in url else '?'}options=-csearch_path%3D{name}"
    from studio.config import get_settings

    monkeypatch.setattr(get_settings(), "database_url", scoped)
    monkeypatch.setattr(get_settings(), "activity_feed", True)
    yield scoped
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(f"DROP SCHEMA {name} CASCADE")


async def test_feed_persists_events_and_replays_after_an_id(pg_schema):
    import psycopg

    from studio.activity_feed import Feed, FeedContext, events_after, recent

    for role in ("story-editor", "genai-artist"):
        f = Feed(FeedContext(campaign_id="cmp-a", role=role, task_id="t"))
        f.started()
        f._send({"campaign_id": "cmp-a", "role": role, "run_id": f.ctx.run_id, "type": "text", "text": "x" * 9000})
        f.close()
    Feed(FeedContext(campaign_id="cmp-b", role="producer")).started()
    await asyncio.sleep(0.5)

    async with await psycopg.AsyncConnection.connect(pg_schema, autocommit=True) as conn:
        all_a = await recent(conn, "cmp-a")
        assert [e["type"] for e in all_a] == ["run_started", "text", "run_started", "text"]
        assert len(all_a[1]["text"]) < 9000                       # recortado, sin el límite de NOTIFY
        after = await events_after(conn, all_a[1]["id"], "cmp-a")
        assert [e["id"] for e in after] == [e["id"] for e in all_a[2:]]
        assert {e["campaign_id"] for e in await recent(conn)} == {"cmp-a", "cmp-b"}   # global


# ===================================================================== guardrails y sesiones
class _Store:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = files

    def exists(self, path: str, branch: str) -> bool:
        return path in self.files

    def get_file(self, ref, dest):
        dest.write_text(self.files[ref.path], encoding="utf-8")
        return dest


def _res(*paths: str, status: str = "done") -> "TaskResult":
    from studio.models import AssetRef

    return TaskResult(task_id="t", role=Role.STORY_EDITOR, status=status, summary="",
                      outputs=[AssetRef(layer=p.split("/")[0], path=p, kind="json") for p in paths])


def test_guardrails_catch_missing_bronze_and_unlabelled_outputs():
    from studio.orchestrator import guardrails

    task = TaskSpec(id="t", role=Role.SOCIAL_STRATEGIST, objective="o")
    store = _Store({"silver/p/v1/copy.json": "{}", "silver/p/copy.json": "{}"})
    ok = guardrails.check(task, _res("silver/p/v1/copy.json"), branch="b", video_id="v1", store=store)
    assert ok == []
    bad = guardrails.check(task, _res("silver/p/v1/no.json", "bronze/x/v1/a.mp4", "silver/p/copy.json"),
                           branch="b", video_id="v1", store=store)
    assert len(bad) == 3 and "no existe" in bad[0] and "bronze" in bad[1] and "video_id" in bad[2]
    # una tarea que el agente no da por terminada no se comprueba
    assert guardrails.check(task, _res("silver/p/v1/no.json", status="failed"), branch="b", video_id="v1",
                            store=store) == []


def test_guardrails_validate_otio_for_the_story_editor():
    from studio.orchestrator import guardrails

    task = TaskSpec(id="t", role=Role.STORY_EDITOR, objective="o")
    store = _Store({"silver/p/v1/cut.otio": "esto no es OTIO"})
    bad = guardrails.check(task, _res("silver/p/v1/cut.otio"), branch="b", video_id="v1", store=store)
    assert len(bad) == 1 and "OTIO" in bad[0]


def test_guardrails_reject_otio_media_outside_the_lake():
    """Un OTIO de mezcla con SFX en library:// no lo puede conformar nadie: se detecta al entregar."""
    from studio.orchestrator import guardrails
    from studio.timeline.otio_tools import build, dumps

    tl = build("mix", 24, [{"path": "silver/p/v1/a/proxy.mp4", "in_s": 0, "dur_s": 1},
                           {"path": "library://pixabay/pop.mp3", "in_s": 0, "dur_s": 0.3}])
    store = _Store({"silver/p/v1/mix.otio": dumps(tl)})
    task = TaskSpec(id="t", role=Role.SOUND_DESIGNER, objective="o")
    bad = guardrails.check(task, _res("silver/p/v1/mix.otio"), branch="b", video_id="v1", store=store)
    assert len(bad) == 1 and "library://pixabay/pop.mp3" in bad[0]


def test_finishing_editor_can_write_silver_but_not_gold():
    from studio.medallion.layers import can_write

    assert can_write("finishing-editor", "silver/p/v1/d/finish/mix_fix.otio")
    assert not can_write("finishing-editor", "gold/p/v1/master.mp4")


def test_session_roundtrip_through_the_lake(tmp_path, monkeypatch):
    from studio.agents import sessions

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "pod-a"))
    cwd = tmp_path / "repo"
    cwd.mkdir()
    sess = sessions._project_for(cwd) / "abc.jsonl"
    sess.parent.mkdir(parents=True)
    sess.write_text('{"turn": 1}\n', encoding="utf-8")

    class Lake(_Store):
        def put_file(self, local, path, branch, kind="json"):
            self.files[path] = local.read_text(encoding="utf-8")

    lake = Lake({})
    assert sessions.save(lake, "b", "cmp-x", "abc") == "silver/_sessions/cmp-x/abc.jsonl"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "pod-b"))       # otro pod, sin la sesión
    assert sessions.restore(lake, "b", "cmp-x", "abc", cwd) is True
    assert (sessions._project_for(cwd) / "abc.jsonl").read_text(encoding="utf-8") == '{"turn": 1}\n'
    assert sessions.restore(lake, "b", "cmp-x", "otra", cwd) is False


async def test_run_task_retries_once_with_the_guardrail_feedback(monkeypatch):
    from studio.agents import sessions
    from studio.models import AssetRef
    from studio.orchestrator import activities

    calls: list[tuple[str, str | None]] = []
    answers = [["silver/p/v1/falta.json"], ["silver/p/v1/copy.json"]]

    async def fake_role(role, prompt, model, feed=None, resume=None):
        calls.append((prompt, resume))
        paths = answers.pop(0)
        out = model(status="done", summary="ok", outputs=[AssetRef(layer="silver", path=p, kind="json") for p in paths])
        res = _FakeResult()
        res.session_id = f"s{len(calls)}"
        return out, res

    monkeypatch.setattr(activities, "run_role", fake_role)
    monkeypatch.setattr(activities, "MediaStore", lambda: _Store({"silver/p/v1/copy.json": "{}"}))
    monkeypatch.setattr(sessions, "save", lambda *a: None)
    inp = _inp([T("t")])
    ti = activities.TaskInput(campaign_id=inp.campaign_id, branch=inp.branch, brief=inp.brief, plan=inp.plan,
                              deliverable=inp.deliverable, task=T("t"))
    res = await activities.run_task(ti)
    assert res.status == "done" and res.outputs[0].path == "silver/p/v1/copy.json"
    assert len(calls) == 2 and "Comprobación automática" in calls[1][0] and calls[1][1] == "s1"
    assert res.cost_usd == pytest.approx(0.02)


# ===================================================================== AG-UI
def test_agent_state_drives_the_office():
    from studio.agui import agent_state

    assert agent_state("tool_call", "mcp__medallion__list_assets") == "reading"
    assert agent_state("tool_call", "Grep") == "reading"
    assert agent_state("tool_call", "mcp__capabilities__get_job") == "waiting_gpu"
    assert agent_state("tool_call", "mcp__medallion__write_json") == "typing"
    assert agent_state("run_finished") == "idle" and agent_state("run_error") == "error"


def test_state_delta_and_steps():
    from studio.agui import state_delta, step_events, with_interrupts

    a = {"stage": "producing", "tasks": {"x": "running"}, "cost_usd": 1.0}
    b = {"stage": "qa#0", "tasks": {"x": "done"}, "cost_usd": 1.0, "qa": {"passed": True}}
    ops = state_delta(a, b).delta
    assert {(o.op if hasattr(o, "op") else o["op"], o.path if hasattr(o, "path") else o["path"]) for o in ops} == {
        ("replace", "/stage"), ("replace", "/tasks"), ("add", "/qa")}
    assert state_delta(b, b) is None
    assert [e.type for e in step_events("producing", "qa#0")] == ["STEP_FINISHED", "STEP_STARTED"]
    assert step_events("x", "x") == []
    st = with_interrupts({"stage": "s"}, ["cmp-1--v1--d1:edit:0"])
    assert st["interrupts"] == [{"id": "cmp-1--v1--d1:edit:0", "reason": "edit"}]


def test_reasoning_blocks_reach_the_feed():
    from studio.activity_feed import FeedContext, events_from_message

    ThinkingBlock = type("ThinkingBlock", (), {"thinking": "pienso en el hook"})  # noqa: N806
    AssistantMessage = type("AssistantMessage", (), {"content": [ThinkingBlock()]})  # noqa: N806
    evs = events_from_message(FeedContext(campaign_id="c", role="producer"), AssistantMessage())
    assert evs[0]["type"] == "reasoning" and evs[0]["text"] == "pienso en el hook"


async def test_publish_package_runs_after_qa_and_lands_in_the_outcome():
    """Fase 5: con QA superado, el paquete de publicación se fabrica siempre (no depende del plan del LLM) y
    sus salidas van al resultado del entregable (y de ahí al manifiesto de gold)."""
    out, st, _ = await _run(_inp([T("a")], gates=False))
    assert packaged == ["d1"] and st.stage == "qa_passed"
    pkg = next(r for r in out.results if r.task_id == "publish-package")
    assert pkg.outputs[0].path.endswith("publish/publish.json")


async def test_no_publish_package_when_qa_fails():
    qa_plan.extend([QAReport(deliverable_id="d1", passed=False, blocking_issues=["x"], checks=[])] * 3)
    out, st, _ = await _run(_inp([T("a")], gates=False))
    assert packaged == [] and st.stage == "qa_failed"


# ---------------------------------------------------------------- sesión en Resolve (ADR-0010)
resolve_calls: list[str] = []
resolve_plan: dict[str, list] = {}   # "prepare" -> [ok|raise] · "master_problems" -> [[...], [...]]


@activity.defn(name="prepare_resolve_session")
async def fake_prepare(i: ResolveSessionInput) -> ResolveSession:
    resolve_calls.append("prepare")
    if (resolve_plan.get("prepare") or ["ok"]).pop(0) == "raise":
        raise ValueError("Resolve cerrado")
    return ResolveSession(project="cmp-x__d1", timeline="d1_sesion_r1", width=1440, height=2560, fps=30,
                          overlays=[{"path": "silver/cmp-x/v1/d1/gfx/overlay_v1.mov", "start": 0}],
                          master_path="silver/cmp-x/v1/d1/master_v1.mp4", notes=["selective"])


@activity.defn(name="render_resolve_session")
async def fake_render_session(i: ResolveSessionInput) -> TaskResult:
    resolve_calls.append(f"render-r{i.revision}")
    ref = AssetRef(layer="silver", path=f"silver/cmp-x/v1/d1/finishing-session/session_r{i.revision}.mov")
    return TaskResult(task_id="resolve-session", role=Role.FINISHING_EDITOR, status=TaskStatus.DONE,
                      summary="ok", outputs=[ref])


@activity.defn(name="render_master_ffmpeg")
async def fake_master(job: CapabilityJob) -> CapabilityResult:
    base, out = (job.params[k].rsplit("/", 1)[-1] for k in ("base_path", "out_path"))
    resolve_calls.append(f"master:{base}->{out}")
    assert job.params["overlays"][0]["path"].endswith("overlay_v1.mov")       # el grafismo vuelve como capa
    problems = (resolve_plan.get("master_problems") or [[]]).pop(0)
    return CapabilityResult(job_id=job.id, capability="render.master", provider="ffmpeg", ok=True,
                            outputs=[AssetRef(layer="silver", path=job.params["out_path"])],
                            detail={"problems": problems})


async def _run_resolve(inp: DeliverableInput, decide):
    """Como _run, con la cola resolve-jobs atendida por las activities falsas de la estación."""
    from studio.orchestrator.worker import _warm_config

    _warm_config()
    fakes = [fake_run, fake_qa, fake_package, fake_prepare, fake_render_session, fake_master]
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=fakes, workflows=[DeliverableWorkflow])
                   for q in [*QUEUES, "resolve-jobs"]]
        async with workers[0], workers[1], workers[2], workers[3]:
            h = await env.client.start_workflow(DeliverableWorkflow.run, inp, id=f"cmp-x--v1--{uuid.uuid4().hex[:6]}",
                                                task_queue="studio-agents")

            async def answer() -> None:
                seen: set[str] = set()
                while True:
                    for g in await h.query(DeliverableWorkflow.gates):
                        if g.status == "pending" and g.id not in seen:
                            ap = decide(g)
                            if ap:
                                seen.add(g.id)
                                await h.signal(DeliverableWorkflow.approve, ap)
                    await asyncio.sleep(0.05)

            bot = asyncio.create_task(answer())
            with env.auto_time_skipping_disabled():
                out = await asyncio.wait_for(h.result(), 60)
            bot.cancel()
            gates = await h.query(DeliverableWorkflow.gates)
    return out, gates


def _resolve_inp() -> DeliverableInput:
    inp = _inp([T("a")], gates=False)
    inp.deliverable.resolve_session = True
    return inp


@pytest.fixture
def _resolve_reset():
    resolve_calls.clear()
    resolve_plan.clear()


async def test_resolve_session_approved_makes_the_next_master_from_the_session(_resolve_reset):
    out, gates = await _run_resolve(_resolve_inp(), lambda g: Approval(gate_id=g.id, approved=True, by="ana"))
    g = next(x for x in gates if x.kind == "resolve-session")
    assert g.payload["command"] == "make resolve-session CAMPAIGN=cmp-x DELIVERABLE=d1" and g.status == "approved"
    assert g.payload["project"] == "cmp-x__d1" and g.payload["expires_at"]
    assert resolve_calls == ["prepare", "render-r1", "master:session_r1.mov->master_v2.mp4"]
    rs = next(r for r in out.results if r.task_id == "resolve-session")
    assert rs.status == TaskStatus.DONE and [o.path.rsplit("/", 1)[-1] for o in rs.outputs] == [
        "session_r1.mov", "master_v2.mp4"]
    assert packaged == ["d1"]                       # QA y paquete siguen después, con el master de la sesión


async def test_resolve_session_skip_keeps_the_ffmpeg_master(_resolve_reset):
    out, gates = await _run_resolve(_resolve_inp(),
                                    lambda g: Approval(gate_id=g.id, approved=False, action="skip", by="ana"))
    rs = next(r for r in out.results if r.task_id == "resolve-session")
    assert resolve_calls == ["prepare"] and rs.status == TaskStatus.SKIPPED and "ana" in rs.summary
    assert out.qa and out.qa.passed


async def test_resolve_station_down_does_not_block_the_deliverable(_resolve_reset):
    resolve_plan["prepare"] = ["raise", "raise"]
    out, gates = await _run_resolve(_resolve_inp(), lambda g: Approval(gate_id=g.id, approved=True))
    assert not any(x.kind == "resolve-session" for x in gates)
    rs = next(r for r in out.results if r.task_id == "resolve-session")
    assert rs.status == TaskStatus.SKIPPED and "no la preparó" in rs.summary and out.qa and out.qa.passed


async def test_resolve_master_out_of_spec_reopens_the_session_with_the_figures(_resolve_reset):
    resolve_plan["master_problems"] = [["true peak 0.4 dBTP por encima de -1"], []]
    out, gates = await _run_resolve(_resolve_inp(), lambda g: Approval(gate_id=g.id, approved=True))
    sessions = sorted((x for x in gates if x.kind == "resolve-session"), key=lambda x: x.id)
    assert len(sessions) == 2 and sessions[1].payload["problems"] == ["true peak 0.4 dBTP por encima de -1"]
    assert resolve_calls[-1] == "master:session_r2.mov->master_v2.mp4"


async def test_no_resolve_session_unless_the_deliverable_asks_for_it(_resolve_reset):
    out, gates = await _run_resolve(_inp([T("a")], gates=False), lambda g: None)
    assert resolve_calls == [] and not any(r.task_id == "resolve-session" for r in out.results)


# ---------------------------------------------------------------- gate de fallo sin esperar (fase 3)
async def test_failure_gate_opens_while_independent_branches_keep_going():
    """a falla mientras b (lenta) sigue: el gate de a se abre ya, y c (que solo depende de b) arranca
    cuando b termina aunque el gate de a siga sin decidir."""
    behaviour["a"] = ["fail", "ok"]
    behaviour["b"] = ["slow"]
    seen: list[tuple[str, float]] = []

    def decide(g):
        seen.append((g.kind, time.monotonic()))
        if not any(k == "c" for e, k, _ in log if e == "end"):
            return None                       # no decide hasta que la rama independiente ha acabado
        return Approval(gate_id=g.id, approved=True, action="retry")

    out, st, gates = await _run(_inp([T("a"), T("b"), T("c", "b")]), decide=decide)
    end_b = next(t for e, k, t in log if e == "end" and k == "b")
    assert seen and seen[0][0] == "task-failed" and seen[0][1] < end_b       # el gate apareció antes que b acabase
    assert [k for e, k, _ in log if e == "start"].count("c") == 1           # c corrió con el gate abierto
    assert st.stage == "qa_passed" and st.tasks["a"] == "done"


async def test_abort_lets_running_branches_finish_and_starts_nothing_new():
    behaviour["a"] = ["fail"]
    behaviour["b"] = ["slow"]
    out, st, gates = await _run(_inp([T("a"), T("b"), T("c", "b")]),
                                decide=lambda g: Approval(gate_id=g.id, approved=False, action="abort",
                                                          notes="no vale"))
    starts = [k for e, k, _ in log if e == "start"]
    assert st.stage == "failed" and "c" not in starts and ("end", "b") in [(e, k) for e, k, _ in log]
