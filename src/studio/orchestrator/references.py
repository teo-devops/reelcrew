"""ReferenceWorkflow (ADR-0012): analizar un vídeo de referencia = medir (media.benchmark) y leer su diseño
(text.style), cada uno como job de capacidad (rutas, colas y reintentos de siempre). Estado consultable en vivo."""

from __future__ import annotations

from pydantic import BaseModel
from temporalio import workflow
from temporalio.exceptions import ChildWorkflowError

with workflow.unsafe.imports_passed_through():
    from studio.models import CapabilityJob, CapabilityResult
    from studio.orchestrator.workflows import CapabilityJobWorkflow


class ReferenceInput(BaseModel):
    ref_id: str
    video_path: str
    out_dir: str                       # silver/_references/{ref_id}
    note: str = ""
    language: str = ""
    branch: str = "main"
    requested_by: str = "human"


class ReferenceStatus(BaseModel):
    ref_id: str
    stage: str = "measuring"           # measuring | reading | done | failed
    error: str = ""
    measure: dict = {}
    style: dict = {}


def root_cause(e: BaseException) -> str:
    """El mensaje de la causa más interna («Activity task failed» no le dice nada a nadie)."""
    while getattr(e, "cause", None) is not None:
        e = e.cause  # type: ignore[assignment]
    return str(e)


@workflow.defn
class ReferenceWorkflow:
    def __init__(self) -> None:
        self._st: ReferenceStatus | None = None

    @workflow.query
    def status(self) -> ReferenceStatus | None:
        return self._st

    @workflow.run
    async def run(self, inp: ReferenceInput) -> ReferenceStatus:
        st = self._st = ReferenceStatus(ref_id=inp.ref_id)
        wid = workflow.info().workflow_id
        common = {"branch": inp.branch, "project": "_references", "requested_by": inp.requested_by}
        try:
            m = await workflow.execute_child_workflow(
                CapabilityJobWorkflow.run, CapabilityJob(
                    id=f"{wid}-measure", capability="media.benchmark",
                    params={"video_path": inp.video_path, "out_dir": inp.out_dir, "language": inp.language},
                    **common), id=f"{wid}-measure", result_type=CapabilityResult)
            st.measure, st.stage = m.detail, "reading"
            s = await workflow.execute_child_workflow(
                CapabilityJobWorkflow.run, CapabilityJob(
                    id=f"{wid}-style", capability="text.style", params={"out_dir": inp.out_dir, "note": inp.note},
                    **common), id=f"{wid}-style", result_type=CapabilityResult)
            st.style, st.stage = s.detail, "done"
        except ChildWorkflowError as e:
            st.stage, st.error = "failed", root_cause(e)[:500]
        return st


async def start_reference(ref_id: str, video_path: str, *, note: str = "", language: str = "",
                          requested_by: str = "human") -> str:
    """Lanza (o relanza) el análisis de una referencia. Devuelve el id del workflow (reference-{ref_id}-{n})."""
    from temporalio.common import WorkflowIDReusePolicy

    from studio.benchmark.library import ref_dir
    from studio.config import get_settings
    from studio.orchestrator.worker import connect

    client = await connect()
    wid = f"reference-{ref_id}"
    await client.start_workflow(
        ReferenceWorkflow.run, ReferenceInput(ref_id=ref_id, video_path=video_path, out_dir=ref_dir(ref_id), note=note,
                                              language=language, requested_by=requested_by),
        id=wid, task_queue=get_settings().queue_agents,
        id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE)
    return wid


async def reference_status(ref_id: str) -> ReferenceStatus | None:
    from studio.orchestrator.worker import connect

    try:
        return await (await connect()).get_workflow_handle(f"reference-{ref_id}").query(ReferenceWorkflow.status)
    except Exception:  # noqa: BLE001 - sin análisis lanzado (o Temporal sin el workflow): no hay estado
        return None
