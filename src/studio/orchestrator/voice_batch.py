"""VoiceBatchWorkflow: lote A/B del estudio de voz. Por cada take, gen.voice (GPU) y después qa.voice (medido).

Los takes corren en paralelo: la cola comfy-voice pone el límite real (backpressure de la GPU). El estado se
consulta en vivo con la query `snapshot` y queda como resultado del workflow al terminar.
"""

from __future__ import annotations

import asyncio

from temporalio import workflow
from temporalio.exceptions import ChildWorkflowError

with workflow.unsafe.imports_passed_through():
    from studio.models import CapabilityJob, CapabilityResult
    from studio.orchestrator.workflows import CapabilityJobWorkflow
    from studio.voice.takes import BatchInput, BatchSnapshot, TakeResult, TakeSpec, batch_dir


@workflow.defn
class VoiceBatchWorkflow:
    def __init__(self) -> None:
        self._snap: BatchSnapshot | None = None

    @workflow.query
    def snapshot(self) -> BatchSnapshot | None:
        return self._snap

    @workflow.run
    async def run(self, inp: BatchInput) -> BatchSnapshot:
        self._snap = BatchSnapshot(batch_id=inp.batch_id, voice_id=inp.voice_id, version=inp.version, text=inp.text,
                                   takes=[TakeResult(take_id=t.take_id, seed=t.seed, overrides=t.overrides)
                                          for t in inp.takes])
        await asyncio.gather(*(self._take(inp, spec, i) for i, spec in enumerate(inp.takes)))
        self._snap.status = "done"
        return self._snap

    async def _job(self, wid: str, job: CapabilityJob) -> CapabilityResult:
        return await workflow.execute_child_workflow(CapabilityJobWorkflow.run, job, id=wid,
                                                     result_type=CapabilityResult)

    async def _take(self, inp: BatchInput, spec: TakeSpec, i: int) -> None:
        assert self._snap is not None
        row = self._snap.takes[i]
        base = f"{workflow.info().workflow_id}--{spec.take_id}"
        common = {"branch": inp.branch, "project": inp.project, "requested_by": inp.requested_by}
        try:
            row.status, row.tts_job = "generating", f"{base}-gen"
            gen = await self._job(row.tts_job, CapabilityJob(
                capability="gen.voice", params={**spec.tts, "asset_id": f"{inp.voice_id}/{inp.batch_id}"}, **common))
            audio = next((o.path for o in gen.outputs if o.kind == "audio"), gen.outputs[0].path if gen.outputs else "")
            if not audio:
                raise ValueError("gen.voice no dejó audio")
            row.audio_path, row.status, row.qa_job = audio, "measuring", f"{base}-qa"
            qa = await self._job(row.qa_job, CapabilityJob(
                capability="qa.voice",
                params={"audio_path": audio, "text": inp.text, "language": inp.language, "lexicon": inp.lexicon,
                        "est_seconds": inp.est_seconds,
                        "out_path": f"{batch_dir(inp.voice_id, inp.batch_id)}/{spec.take_id}.qa.json"},
                **common))
            row.qa, row.status = qa.detail, "done"
        except ChildWorkflowError as e:
            row.status, row.error = "failed", str(e.cause or e)
