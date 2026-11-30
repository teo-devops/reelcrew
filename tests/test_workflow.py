"""Test end-to-end del orquestador con el entorno de tiempo simulado de Temporal y activities falsas.
Valida: fan-out por entregable, DAG por oleadas, gates humanos, QA y promoción a gold.
"""

import asyncio
import json
import uuid

import pytest
from temporalio import activity
from temporalio.client import WorkflowFailureError
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from studio.models import (
    Approval,
    AssetRef,
    Brief,
    CapabilityJob,
    CapabilityResult,
    CreativePlan,
    DeliverableSpec,
    GateInfo,
    KitsuRef,
    PackageInput,
    ProductionPlan,
    QAReport,
    Role,
    TaskGraph,
    TaskResult,
    TaskSpec,
    TaskStatus,
    VideoTopic,
)
from studio.orchestrator import activities as real
from studio.orchestrator.workflows import CampaignWorkflow, CapabilityJobWorkflow, DeliverableWorkflow

QUEUES = ["studio-agents", "studio-media", "resolve-edge", "comfy-video"]
calls: list[str] = []


@activity.defn(name="prepare_campaign_branch")
async def f_branch(cid: str) -> str:
    return f"campaign-{cid}"


@activity.defn(name="enrich_to_silver")
async def f_enrich(cid: str, branch: str, sources: list) -> list:
    return []


@activity.defn(name="plan_creative")
async def f_plan(brief: Brief, silver: list) -> CreativePlan:
    vids = brief.effective_videos()
    if len(vids) == 1:   # brief "clásico": un vídeo, dos plataformas (video_id lo asigna el workflow)
        return CreativePlan(brief_id=brief.id, concept="c", key_message="m", look_and_feel="l",
                            sound_direction="s", deliverables=[
                                DeliverableSpec(id="d1", name="tt", platform="tiktok", duration_s=30, aspect="9:16"),
                                DeliverableSpec(id="d2", name="yt", platform="youtube_shorts", duration_s=40,
                                                aspect="9:16")])
    return CreativePlan(brief_id=brief.id, concept="c", key_message="m", look_and_feel="l", sound_direction="s",
                        deliverables=[DeliverableSpec(id=f"{v.id}-{p}", video_id=v.id, name=f"{v.title} {p}",
                                                      platform=p, duration_s=30, aspect="9:16")
                                      for v in vids for p in v.platforms])


@activity.defn(name="plan_production")
async def f_prod(brief: Brief, plan: CreativePlan) -> ProductionPlan:
    def graph(d: str) -> TaskGraph:
        return TaskGraph(deliverable_id=d, tasks=[
            TaskSpec(id="edit", role=Role.STORY_EDITOR, objective="o", human_gate=True),
            TaskSpec(id="color", role=Role.COLORIST, objective="o", depends_on=["edit"]),
            TaskSpec(id="copy", role=Role.SOCIAL_STRATEGIST, objective="o"),
            TaskSpec(id="render", role=Role.STORY_EDITOR, objective="o", depends_on=["color"])])
    return ProductionPlan(brief_id=brief.id, graphs=[graph(d.id) for d in plan.deliverables])


@activity.defn(name="run_task")
async def f_run(i: real.TaskInput) -> TaskResult:
    calls.append(f"{i.deliverable.id}:{i.task.id}:{activity.info().task_queue}")
    return TaskResult(task_id=i.task.id, role=i.task.role, status=TaskStatus.DONE, summary="ok", cost_usd=0.1)


@activity.defn(name="qa_deliverable")
async def f_qa(i: real.QAInput) -> QAReport:
    return QAReport(deliverable_id=i.deliverable.id, passed=True, checks=[])


@activity.defn(name="promote_to_gold")
async def f_gold(cid: str, branch: str, manifests: list) -> str:
    return "ref123"


kitsu_published: list[str] = []


@activity.defn(name="publish_gate_to_kitsu")
async def f_kitsu(info: GateInfo) -> KitsuRef:
    kitsu_published.append(info.id)
    return KitsuRef(url=f"http://kitsu/{info.id}", task_id=f"k-{len(kitsu_published)}")


@activity.defn(name="comfy_generate")
async def f_comfy(job: CapabilityJob) -> CapabilityResult:
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "",
                            ok=True, detail={"queue": activity.info().task_queue})


@activity.defn(name="runpod_comfy_generate")
async def f_runpod(job: CapabilityJob) -> CapabilityResult:
    return CapabilityResult(job_id=job.id, capability=job.capability, provider=job.provider or "",
                            ok=True, detail={"queue": activity.info().task_queue})


@activity.defn(name="package_deliverable")
async def f_package(i: PackageInput) -> TaskResult:
    calls.append("package")
    return TaskResult(task_id="publish-package", role=Role.FINISHING_EDITOR, status=TaskStatus.DONE, summary="ok")


FAKES = [f_branch, f_enrich, f_plan, f_prod, f_run, f_qa, f_gold, f_comfy, f_kitsu, f_runpod, f_package,
         real.resolve_review_targets, real.route_capability]


@pytest.mark.asyncio
async def test_capability_job_routes_to_gpu_queue():
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=FAKES,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow])
                   for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            res = await env.client.execute_workflow(
                CapabilityJobWorkflow.run,
                CapabilityJob(capability="gen.video", params={"template": "txt2img_basic"}),
                id=f"job-{uuid.uuid4().hex[:6]}", task_queue="studio-agents")
    assert res.ok and res.provider == "comfy-local" and res.detail["queue"] == "comfy-video"
    assert res.detail["route_reason"] == "default"


@pytest.mark.asyncio
async def test_get_job_returns_finished_result():
    """get_job es lo que consulta el MCP capabilities: debe devolver el resultado tipado ya serializado."""
    from studio.orchestrator.client import Studio

    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=FAKES,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow])
                   for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            studio = Studio(env.client)
            wid = await studio.submit_job(CapabilityJob(capability="gen.video",
                                                        params={"template": "txt2img_basic"}))
            st = await studio.get_job(wid, wait_s=30)
    assert st["status"] == "COMPLETED", st
    assert st["result"]["ok"] is True and st["result"]["provider"] == "comfy-local"


@pytest.mark.asyncio
async def test_campaign_end_to_end():
    calls.clear()
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=FAKES,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow])
                   for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            wid = f"cmp-{uuid.uuid4().hex[:6]}"
            h = await env.client.start_workflow(
                CampaignWorkflow.run, Brief(title="t", objective="o"), id=wid, task_queue="studio-agents")

            async def approve_all_pending() -> None:
                while True:  # hasta que se cancele al terminar la campaña
                    st = await h.query(CampaignWorkflow.status)
                    for g in st.pending_gates:
                        await h.signal(CampaignWorkflow.approve, Approval(gate_id=g, approved=True))
                    for child in st.children:
                        try:
                            cst = await env.client.get_workflow_handle(child).query(DeliverableWorkflow.status)
                        except Exception:
                            continue
                        for g in cst.pending_gates:
                            await env.client.get_workflow_handle(child).signal(
                                DeliverableWorkflow.approve, Approval(gate_id=g, approved=True))
                    if st.stage == "done":
                        return
                    await asyncio.sleep(0.05)

            approver = asyncio.create_task(approve_all_pending())
            # Sin saltar el reloj mientras hay gates esperando: si no, caducarían antes de aprobarlos.
            with env.auto_time_skipping_disabled():
                result = await asyncio.wait_for(h.result(), 120)  # falla en vez de colgar la suite
            approver.cancel()

    assert result["promoted"] is True
    assert sorted(result["delivered"]) == ["d1", "d2"]
    # Sin Resolve habilitado (por defecto), el acabado corre en el cluster (ADR-0009)
    assert any(c.endswith(":studio-agents") and ":color:" in c for c in calls)
    assert not any(c.endswith(":resolve-edge") for c in calls)
    assert any(c.endswith(":studio-agents") and ":edit:" in c for c in calls)  # montaje OTIO -> cluster
    assert any(c.endswith(":studio-agents") and ":copy:" in c for c in calls)
    assert abs(result["cost_usd"] - 0.8) < 1e-6


@pytest.mark.asyncio
async def test_campaign_with_videos_gates_and_kitsu():
    """Campaña con 2 vídeos (temáticas) x plataformas; gates con qué revisar; media en Kitsu; un rechazo."""
    calls.clear()
    kitsu_published.clear()
    brief = Brief(title="Vlog", objective="o", videos=[
        VideoTopic(id="v1", title="Ep 1", topic="Elegir zapatilla", platforms=["tiktok", "youtube_shorts"]),
        VideoTopic(id="v2", title="Ep 2", topic="Primer trail", platforms=["tiktok"])])
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=FAKES,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow])
                   for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            wid = f"cmp-{uuid.uuid4().hex[:6]}"
            h = await env.client.start_workflow(CampaignWorkflow.run, brief, id=wid, task_queue="studio-agents")
            seen: dict[str, GateInfo] = {}
            rejected_once = False

            async def decide_all() -> None:
                nonlocal rejected_once
                while True:  # hasta que se cancele al terminar la campaña
                    st = await h.query(CampaignWorkflow.status)
                    handles = [(h, CampaignWorkflow)] + [
                        (env.client.get_workflow_handle(c), DeliverableWorkflow) for c in st.children]
                    for hd, wf in handles:
                        try:
                            gates = await hd.query(wf.gates)
                        except Exception:
                            continue
                        for g in gates:
                            if g.status != "pending":
                                continue
                            seen[g.id] = g
                            # el primer picture lock se rechaza con notas: el rol debe rehacer con ese feedback
                            ok = not (g.task_id == "edit" and not rejected_once)
                            rejected_once = rejected_once or not ok
                            await hd.signal(wf.approve, Approval(gate_id=g.id, approved=ok,
                                                                 notes="" if ok else "hook más corto"))
                    if st.stage == "done":
                        return
                    await asyncio.sleep(0.05)

            decider = asyncio.create_task(decide_all())
            with env.auto_time_skipping_disabled():
                result = await asyncio.wait_for(h.result(), 120)  # falla en vez de colgar la suite
            decider.cancel()
            st = await h.query(CampaignWorkflow.status)

    assert result["promoted"] is True
    assert sorted(result["delivered"]) == ["v1-tiktok", "v1-youtube_shorts", "v2-tiktok"]
    assert sorted(st.children) == sorted([f"{wid}--v1--v1-tiktok", f"{wid}--v1--v1-youtube_shorts",
                                          f"{wid}--v2--v2-tiktok"])
    assert [v["topic"] for v in st.videos] == ["Elegir zapatilla", "Primer trail"]
    plan_gate = seen[f"{wid}:creative-plan:r0"]
    assert plan_gate.review_in == "web" and plan_gate.payload["plan"]["concept"] == "c"
    edit_gates = [g for g in seen.values() if g.task_id == "edit"]
    assert edit_gates and all(g.review_in == "kitsu" and g.kitsu_url for g in edit_gates)   # picture lock -> Kitsu
    assert all(g.video_id in {"v1", "v2"} and g.payload["summary"] == "ok" for g in edit_gates)
    assert any(g.id.endswith(":edit:1") for g in edit_gates)                                  # hubo revisión
    assert f"{wid}:final-review:0" in seen and seen[f"{wid}:final-review:0"].review_in == "web"
    assert set(result["cost_by_role"]) >= {"story-editor", "colorist", "social-strategist"}


@activity.defn(name="publish_gate_to_kitsu")
async def f_kitsu_down(info: GateInfo) -> KitsuRef:
    raise RuntimeError("Kitsu caído")


@pytest.mark.asyncio
async def test_kitsu_down_falls_back_to_web_and_unapproved_plan_stops():
    """Kitsu caído no tumba la campaña (el gate pasa a la web); un plan rechazado 3 veces no se produce."""
    fakes = [f for f in FAKES if f is not f_kitsu] + [f_kitsu_down]
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=fakes,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow])
                   for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            h = await env.client.start_workflow(CampaignWorkflow.run, Brief(title="t", objective="o"),
                                                id=f"cmp-{uuid.uuid4().hex[:6]}", task_queue="studio-agents")

            async def reject_plans() -> None:
                while True:  # hasta que se cancele al terminar la campaña
                    for g in await h.query(CampaignWorkflow.gates):
                        if g.status == "pending":
                            await h.signal(CampaignWorkflow.approve,
                                           Approval(gate_id=g.id, approved=False, notes="no"))
                    await asyncio.sleep(0.05)

            rejecter = asyncio.create_task(reject_plans())
            with env.auto_time_skipping_disabled():
                result = await asyncio.wait_for(h.result(), 120)  # falla en vez de colgar la suite
            rejecter.cancel()
            gates = await h.query(CampaignWorkflow.gates)
    assert result["promoted"] is False and result["notes"] == "Plan creativo no aprobado"
    assert [g.status for g in gates] == ["rejected"] * 3


@pytest.mark.asyncio
async def test_kitsu_down_gate_is_reviewed_on_web():
    calls.clear()
    fakes = [f for f in FAKES if f is not f_kitsu] + [f_kitsu_down]
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=fakes,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow])
                   for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            h = await env.client.start_workflow(CampaignWorkflow.run, Brief(title="t", objective="o"),
                                                id=f"cmp-{uuid.uuid4().hex[:6]}", task_queue="studio-agents")
            edit_gates: list[GateInfo] = []

            async def approve_all() -> None:
                while True:  # hasta que se cancele al terminar la campaña
                    st = await h.query(CampaignWorkflow.status)
                    for hd, wf in [(h, CampaignWorkflow)] + [
                            (env.client.get_workflow_handle(c), DeliverableWorkflow) for c in st.children]:
                        try:
                            gates = await hd.query(wf.gates)
                        except Exception:
                            continue
                        for g in gates:
                            if g.status == "pending":
                                if g.task_id == "edit":
                                    edit_gates.append(g)
                                await hd.signal(wf.approve, Approval(gate_id=g.id, approved=True))
                    await asyncio.sleep(0.05)

            approver = asyncio.create_task(approve_all())
            with env.auto_time_skipping_disabled():
                result = await asyncio.wait_for(h.result(), 120)  # falla en vez de colgar la suite
            approver.cancel()
    assert result["promoted"] is True
    assert edit_gates and all(g.review_in == "web" and "Kitsu no disponible" in g.notes for g in edit_gates)


@pytest.mark.asyncio
async def test_gpu_busy_overflows_to_cloud_gpu(monkeypatch):
    """Sin worker en comfy-image (GPU propia apagada/ocupada) el job pasa a RunPod tras `after_s`."""
    from studio import platforms
    from studio.config import get_settings
    s = get_settings()
    for k, v in {"runpod_enabled": True, "runpod_endpoint_image": "ep"}.items():
        monkeypatch.setattr(s, k, v)
    caps = json.loads(json.dumps(platforms.capabilities()))
    caps["gen.image"]["overflow"]["after_s"] = 5
    monkeypatch.setattr(platforms, "capabilities", lambda: caps)
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        # Solo hay workers para studio-agents y gen-cloud: nadie atiende comfy-image
        workers = [Worker(env.client, task_queue=q, activities=FAKES, workflows=[CapabilityJobWorkflow])
                   for q in ("studio-agents", "gen-cloud")]
        async with workers[0], workers[1]:
            res = await env.client.execute_workflow(
                CapabilityJobWorkflow.run, CapabilityJob(capability="gen.image", params={"template": "txt2img_basic"}),
                id=f"job-{uuid.uuid4().hex[:6]}", task_queue="studio-agents")
    assert res.provider == "runpod-serverless" and res.detail["queue"] == "gen-cloud"
    assert res.detail["overflow_from"] == "comfy-local"


@pytest.mark.asyncio
async def test_enrichment_transcribes_each_video_in_its_language_before_the_plan():
    """Fase 3: tras el enriquecimiento, cada vídeo (proxy) se transcribe en paralelo en studio-media con el idioma
    de su vídeo, y transcript/scenes llegan al plan creativo. Uno que falle no para la campaña."""
    seen_silver: list[str] = []
    transcribed: list[tuple[str, str]] = []

    @activity.defn(name="enrich_to_silver")
    async def enrich(cid: str, branch: str, sources: list) -> list:
        return [AssetRef(layer="silver", path=f"silver/{cid}/a{n}/proxy.mp4", kind="video",
                         meta={"source": s["path"]}) for n, s in enumerate(sources)]

    @activity.defn(name="transcribe_whisper")
    async def transcribe(job: CapabilityJob) -> CapabilityResult:
        transcribed.append((job.params["out_dir"].rsplit("/", 1)[-1], job.params["language"]))
        if job.params["out_dir"].endswith("a2"):
            raise ValueError("whisper se cae")
        return CapabilityResult(job_id=job.id, capability=job.capability, provider="whisper", ok=True,
                                outputs=[AssetRef(layer="silver", path=f"{job.params['out_dir']}/{n}", kind="json")
                                         for n in ("transcript.json", "sentences.json")])

    analyzed: list[str] = []

    @activity.defn(name="analyze_transcript_job")
    async def analyze(job: CapabilityJob) -> CapabilityResult:
        analyzed.append(job.params["sentences_path"])
        out = job.params["sentences_path"].replace("sentences.json", "semantics.json")
        return CapabilityResult(job_id=job.id, capability=job.capability, provider="claude", ok=True,
                                outputs=[AssetRef(layer="silver", path=out, kind="json")])

    @activity.defn(name="plan_creative")
    async def plan(brief: Brief, silver: list) -> CreativePlan:
        seen_silver.extend(a["path"] for a in silver)
        raise ValueError("basta: solo se prueba lo que llega al plan")

    src = lambda p: AssetRef(layer="bronze", path=p)   # noqa: E731
    brief = Brief(title="t", objective="o", language="es", require_human_gates=False, videos=[
        VideoTopic(id="v1", title="1", topic="t", source_assets=[src("bronze/x/1.mp4")]),
        VideoTopic(id="v2", title="2", topic="t", language="en", source_assets=[src("bronze/x/2.mp4"),
                                                                                  src("bronze/x/3.mp4")])])
    fakes = [f for f in FAKES if f.__name__ not in ("f_enrich", "f_plan")] + [enrich, transcribe, plan, analyze]
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        workers = [Worker(env.client, task_queue=q, activities=fakes,
                          workflows=[CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow]) for q in QUEUES]
        async with workers[0], workers[1], workers[2], workers[3]:
            h = await env.client.start_workflow(CampaignWorkflow.run, brief, id=f"cmp-{uuid.uuid4().hex[:6]}",
                                                task_queue="studio-agents")
            with pytest.raises(WorkflowFailureError):      # el plan creativo falso corta la campaña ahí
                await asyncio.wait_for(h.result(), 60)
    assert sorted(set(transcribed)) == [("a0", "es"), ("a1", "en"), ("a2", "en")]
    assert transcribed.count(("a2", "en")) == 2                              # reintenta una vez y sigue
    assert sum(p.endswith("/transcript.json") for p in set(seen_silver)) == 2   # el de a2 falló y no tumbó nada
    assert len(set(analyzed)) == 2 and all(p.endswith("/sentences.json") for p in analyzed)   # una por vídeo
    assert sum(p.endswith("/semantics.json") for p in set(seen_silver)) == 2           # y llega al plan creativo
