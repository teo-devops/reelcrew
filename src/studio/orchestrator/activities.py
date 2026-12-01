"""Activities de Temporal: aquí vive todo lo no determinista (LLMs, ffmpeg, S3, APIs).

Temporal reintenta, hace timeout y heartbeat de cada activity; si un pod muere a mitad
de un render o de una sesión de agente, el workflow continúa desde la última activity completada.
"""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from temporalio import activity

from studio.activity_feed import FeedContext
from studio.agents.runtime import run_role
from studio.config import get_settings
from studio.integrations.kitsu import publish_gate_to_kitsu
from studio.medallion import campaign_branch, gold_manifest_path, media, silver_path
from studio.medallion.layers import Layer, slug
from studio.medallion.store import MediaStore
from studio.models import (
    AssetRef,
    Brief,
    CapabilityJob,
    CapabilityResult,
    CreativePlan,
    DeliverableSpec,
    ProductionPlan,
    QACheck,
    QAReport,
    Role,
    TaskResult,
    TaskSpec,
    TaskStatus,
    VideoTopic,
)
from studio.orchestrator import dag
from studio.orchestrator.treatments import apply_treatments, graph_problems, normalize_graph
from studio.platforms import choose_route, platform_spec, review


# ---------------------------------------------------------------- inputs
class TaskInput(BaseModel):
    campaign_id: str
    branch: str
    brief: Brief
    plan: CreativePlan
    deliverable: DeliverableSpec
    task: TaskSpec
    upstream: list[TaskResult] = []
    video: VideoTopic | None = None   # vídeo (temática) al que pertenece el entregable
    silver_assets: list[AssetRef] = []
    feedback: str = ""             # notas de rechazo humano o de QA para revisiones
    resume_session: str = ""       # sesión del intento anterior: la revisión continúa esa conversación


class QAInput(BaseModel):
    campaign_id: str
    branch: str
    deliverable: DeliverableSpec
    results: list[TaskResult]


def _ctx(i: TaskInput) -> str:
    return json.dumps({
        "campaign_id": i.campaign_id, "lakefs_branch": i.branch,
        "brief": i.brief.model_dump(mode="json"),
        "creative_plan": i.plan.model_dump(mode="json"),
        "video": i.video.model_dump(mode="json") if i.video else None,
        "deliverable": i.deliverable.model_dump(mode="json"),
        "platform_spec": platform_spec(i.deliverable.platform),
        "upstream_results": [r.model_dump(mode="json") for r in i.upstream],
        "silver_assets": [a.model_dump(mode="json") for a in i.silver_assets],
    }, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- config que debe quedar en el historial
@activity.defn
async def resolve_review_targets() -> dict:
    """Dónde se revisa cada gate (config/review.yaml), fijado al arrancar la campaña.

    Se ejecuta como local activity: el resultado queda en el historial, así que cambiar review.yaml
    no altera campañas en curso (el replay no puede divergir).
    """
    return review()


@activity.defn
async def route_capability(job: CapabilityJob) -> dict:
    """Provider (y desborde) de un job de capacidad, fijado en el historial como local activity:
    cambiar capabilities.yaml, preferencias o credenciales no altera jobs en curso."""
    return choose_route(job.capability, explicit=job.provider, campaign=job.campaign_providers,
                        role=job.requested_by, template=str(job.params.get("template", "")))


# ---------------------------------------------------------------- data layer
@activity.defn
async def prepare_campaign_branch(campaign_id: str) -> str:
    branch = campaign_branch(campaign_id)
    MediaStore().ensure_branch(branch)
    return branch


ENRICH_PARALLEL = 3      # vídeos a la vez: ffmpeg ya usa varios núcleos por vídeo


def _enrich_one(store: MediaStore, src: AssetRef, local: Path, asset_id: str, project: str, branch: str,
                work: Path, sources: list[str]) -> list[AssetRef]:
    probe = media.probe(local)
    proxy = media.make_proxy(local, work / asset_id / "proxy.mp4")
    audio = media.extract_audio(local, work / asset_id / "audio.wav")
    sheet = media.contact_sheet(local, work / asset_id / "contact.jpg")
    store.put_json(probe, silver_path(project, asset_id, "probe.json"), branch)
    meta = {"source": src.path, "duration": probe.get("format", {}).get("duration")}
    if len(sources) > 1:
        meta["duplicates"] = ", ".join(p for p in sources if p != src.path)
    return [store.put_file(proxy, silver_path(project, asset_id, "proxy.mp4"), branch, "video", meta),
            store.put_file(audio, silver_path(project, asset_id, "audio.wav"), branch, "audio", meta),
            store.put_file(sheet, silver_path(project, asset_id, "contact.jpg"), branch, "image", meta)]


@activity.defn
async def enrich_to_silver(campaign_id: str, branch: str, sources: list[AssetRef]) -> list[AssetRef]:
    """Bronze -> Silver determinista: probe, proxy, audio, hoja de contactos. Varios vídeos a la vez y cada
    contenido una sola vez: el mismo fichero subido dos veces (mismo checksum) se procesa una vez y queda
    anotado en `silver/{campaña}/enrich.json`. La transcripción y las escenas las lanza el workflow después
    (media.transcribe en studio-media), en paralelo por vídeo."""
    store = MediaStore()
    project = campaign_id
    videos = [s for s in sources if s.kind == "video"]
    sem = asyncio.Semaphore(ENRICH_PARALLEL)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        async def fetch(src: AssetRef, n: int) -> tuple[AssetRef, Path, str]:
            async with sem:
                activity.heartbeat(src.path)
                local = await asyncio.to_thread(store.get_file, src, work / "in" / str(n) / Path(src.path).name)
                return src, local, (src.checksum or await asyncio.to_thread(media.sha256, local))[:16]

        fetched = await asyncio.gather(*(fetch(s, n) for n, s in enumerate(videos)))
        by_id: dict[str, list[tuple[AssetRef, Path]]] = {}
        for src, local, asset_id in fetched:
            by_id.setdefault(asset_id, []).append((src, local))

        async def enrich(asset_id: str, copies: list[tuple[AssetRef, Path]]) -> list[AssetRef]:
            async with sem:
                activity.heartbeat(f"{asset_id} ({copies[0][0].path})")
                src, local = copies[0]
                return await asyncio.to_thread(_enrich_one, store, src, local, asset_id, project, branch, work,
                                               [c[0].path for c in copies])

        groups = await asyncio.gather(*(enrich(a, c) for a, c in by_id.items()))
    out = [ref for g in groups for ref in g]
    summary = {"assets": {a: [c[0].path for c in copies] for a, copies in by_id.items()},
               "duplicates": {a: [c[0].path for c in copies] for a, copies in by_id.items() if len(copies) > 1}}
    out.append(store.put_json(summary, f"silver/{slug(project)}/enrich.json", branch))
    store.commit(branch, f"silver: enrich {len(by_id)} vídeos ({len(videos)} fuentes)", {"campaign": campaign_id})
    return out


@activity.defn
async def promote_to_gold(campaign_id: str, branch: str, manifests: list[dict]) -> str:
    store = MediaStore()
    for m in manifests:
        store.put_json(m, gold_manifest_path(campaign_id, m["deliverable_id"], m.get("version", 1)), branch)
    store.commit(branch, f"gold: {len(manifests)} entregables aprobados", {"campaign": campaign_id})
    return store.merge(branch, message=f"Campaign {campaign_id}: promote to gold")


# ---------------------------------------------------------------- agentes
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def assign_videos(plan: CreativePlan, videos: list[VideoTopic]) -> CreativePlan:
    """Cada entregable debe pertenecer a un vídeo del brief (con un solo vídeo se asigna solo)
    y tener un id único y seguro: forma parte de ids de workflows y de gates."""
    seen: set[str] = set()
    for d in plan.deliverables:
        if not SAFE_ID.match(d.id):
            raise ValueError(f"Id de entregable no válido '{d.id}': solo letras, números, '-' y '_'")
        if d.id in seen:
            raise ValueError(f"Id de entregable repetido '{d.id}': debe ser único en toda la campaña")
        seen.add(d.id)
    ids = {v.id for v in videos}
    for d in plan.deliverables:
        if d.video_id in ids:
            continue
        if len(videos) == 1:
            d.video_id = videos[0].id
        else:
            raise ValueError(f"Entregable {d.id} con video_id '{d.video_id}' desconocido. Válidos: {sorted(ids)}")
    missing = ids - {d.video_id for d in plan.deliverables}
    if missing:
        raise ValueError(f"Vídeos sin entregables en el plan: {sorted(missing)}")
    return plan


def style_notes(videos: list[VideoTopic], store: Any = None, *, criteria: bool = False) -> str:
    """Estilo de referencia de cada vídeo (ADR-0012) para los prompts: la ficha (STYLE.md) para la dirección
    creativa o, con `criteria`, los criterios medibles por plataforma para el productor. Vacío si no hay."""
    from studio.benchmark.apply import style_to_params
    from studio.benchmark.library import load_style, load_style_md

    refs = {v.style_reference for v in videos if v.style_reference}
    if not refs:
        return ""
    store = store or MediaStore()
    out = []
    for v in videos:
        if not v.style_reference:
            continue
        if criteria:
            style = load_style(store, v.style_reference)
            if not style:
                continue
            for plat in v.platforms:
                p = style_to_params(style, platform_spec(plat))
                out.append(f"- {v.id} · {plat}: " + "; ".join(p["criteria"])
                           + (f" (ajustado: {'; '.join(p['adjusted'])})" if p["adjusted"] else ""))
        elif md := load_style_md(store, v.style_reference):
            out.append(f"### Vídeo {v.id} · referencia `{v.style_reference}`\n{md[:5000]}")
    if not out:
        return ""
    head = ("CRITERIOS DE ESTILO (de la referencia elegida; úsalos como criterios de aceptación de las tareas de "
            "montaje, grafismo y master):\n" if criteria else
            "ESTILO DE REFERENCIA (replica su estructura y su lenguaje visual, no su contenido; las cifras están "
            "medidas):\n")
    return head + "\n".join(out)


@activity.defn
async def plan_creative(brief: Brief, silver_assets: list[AssetRef]) -> CreativePlan:
    videos = brief.effective_videos()
    prompt = (
        "Convierte este brief en un plan creativo. La campaña tiene VARIOS VÍDEOS, cada uno con su "
        "temática; genera entregables por vídeo y por plataforma (las del vídeo) y pon en cada "
        "entregable el `video_id` del vídeo al que pertenece. Cada vídeo trae `treatments`: lo marcado "
        "es obligatorio y la `intensity` fija cuánto se transforma. Usa la skill `brief-to-creative-plan`.\n\n"
        f"VÍDEOS:\n{json.dumps([v.model_dump(mode='json') for v in videos], ensure_ascii=False, indent=2)}\n\n"
        f"BRIEF:\n{brief.model_dump_json(indent=2)}\n\n"
        f"MATERIAL DISPONIBLE (silver):\n{json.dumps([a.model_dump(mode='json') for a in silver_assets])}"
    )
    if notes := await asyncio.to_thread(style_notes, videos):
        prompt += "\n\n" + notes
    plan, _ = await run_role(Role.CREATIVE_DIRECTOR, prompt, CreativePlan,
                             feed=FeedContext(campaign_id=activity.info().workflow_id, role=Role.CREATIVE_DIRECTOR,
                                              task_id="creative-plan"))
    return apply_treatments(assign_videos(plan, videos), videos,  # type: ignore[arg-type]
                            resolve_session_enabled=get_settings().resolve_session_enabled)


@activity.defn
async def plan_production(brief: Brief, plan: CreativePlan) -> ProductionPlan:
    prompt = (
        "Descompón el plan creativo en un TaskGraph por entregable (fan-out). Maximiza el paralelismo "
        "seguro, marca human_gate en hitos creativos (picture lock, color look, versión final). "
        "Cada entregable trae sus marcas (needs_*, edit_mode, intensity): cada marca necesita su tarea. "
        "Usa la skill `production-task-decomposition`.\n\n"
        f"Roles válidos: {[r.value for r in Role]}\n\n"
        f"BRIEF:\n{brief.model_dump_json(indent=2)}\n\nPLAN:\n{plan.model_dump_json(indent=2)}"
    )
    if notes := await asyncio.to_thread(style_notes, brief.effective_videos(), criteria=True):
        prompt += "\n\n" + notes
    prod, _ = await run_role(Role.PRODUCER, prompt, ProductionPlan,
                             feed=FeedContext(campaign_id=activity.info().workflow_id, role=Role.PRODUCER,
                                              task_id="production-plan"))
    check_production(plan, prod)  # type: ignore[arg-type]
    return prod  # type: ignore[return-value]


def check_production(plan: CreativePlan, prod: ProductionPlan) -> None:
    """Exactamente un grafo válido por entregable del plan, con ids de tarea seguros."""
    want = [d.id for d in plan.deliverables]
    got = [g.deliverable_id for g in prod.graphs]
    if sorted(got) != sorted(want):
        raise ValueError(f"Hace falta un TaskGraph por entregable. Plan: {sorted(want)}; grafos: {sorted(got)}")
    for g in prod.graphs:
        dag.validate(g)
        bad = [t.id for t in g.tasks if not SAFE_ID.match(t.id)]
        if bad:
            raise ValueError(f"Ids de tarea no válidos en {g.deliverable_id}: {bad}")
    by_id = {d.id: d for d in plan.deliverables}
    for g in prod.graphs:
        normalize_graph(g, by_id[g.deliverable_id])
    problems = [p for g in prod.graphs for p in graph_problems(g, by_id[g.deliverable_id])]
    if problems:
        raise ValueError("El grafo no cumple lo pedido en el brief: " + "; ".join(problems))


class _AgentTaskOut(BaseModel):
    # El agente solo decide si cumple o no: los demás estados (pending, awaiting_approval…) son del workflow.
    # Con el enum completo inventaba "blocked"/"partial" y la salida no validaba (la tarea se perdía).
    status: Literal["done", "failed"]
    summary: str
    outputs: list[AssetRef] = []


def _criteria(i: TaskInput) -> str:
    return "## Criterios de aceptación\n" + "\n".join(f"- {c}" for c in i.task.acceptance_criteria)


_STATUS_RULE = ('status: "done" solo si cumples TODOS los criterios; si no (bloqueada, parcial, falta algo), '
                '"failed" y explica en summary qué falta y qué haría falta. outputs = assets escritos.')


def _task_prompt(i: TaskInput, resumed: bool) -> str:
    if resumed:   # la conversación ya tiene el contexto: solo lo nuevo
        return (f"# Revisión de la tarea {i.task.id}\n{i.feedback}\n\n{_criteria(i)}\n\n" + _STATUS_RULE)
    return (
        f"# Tarea {i.task.id} ({i.task.role})\n{i.task.objective}\n\n" + _criteria(i)
        + (f"\n\n## Feedback a resolver (revisión)\n{i.feedback}" if i.feedback else "")
        + f"\n\n## Contexto\n```json\n{_ctx(i)}\n```\n" + _STATUS_RULE
    )


@activity.defn
async def run_task(i: TaskInput) -> TaskResult:
    """Activity genérica: ejecuta cualquier rol. Se registra en todas las colas;
    el workflow decide la cola según el rol (cluster vs workstation con Resolve).

    Después pasan los guardrails deterministas: si fallan, el mismo agente recibe UN reintento con el
    problema exacto (reanudando su sesión) antes de que la tarea llegue a una persona."""
    from studio.agents import sessions
    from studio.config import get_settings
    from studio.orchestrator import guardrails

    store = MediaStore()
    cwd = get_settings().repo_root

    def feed() -> FeedContext:
        return FeedContext(campaign_id=i.campaign_id, role=i.task.role, task_id=i.task.id,
                           deliverable_id=i.deliverable.id, video_id=i.deliverable.video_id)

    async def attempt(prompt: str, resume: str | None) -> tuple[_AgentTaskOut, Any]:
        out, res = await run_role(i.task.role, prompt, _AgentTaskOut, feed=feed(), resume=resume)
        sessions.save(store, i.branch, i.campaign_id, res.session_id)
        return out, res  # type: ignore[return-value]

    resume = i.resume_session if i.resume_session and await asyncio.to_thread(
        sessions.restore, store, i.branch, i.campaign_id, i.resume_session, cwd) else None
    try:
        out, res = await attempt(_task_prompt(i, resumed=bool(resume)), resume)
    except RuntimeError:
        if not resume:
            raise
        resume = None   # la sesión no se pudo retomar: de cero, con el contexto completo
        out, res = await attempt(_task_prompt(i, resumed=False), None)
    cost = res.total_cost_usd or 0.0
    result = TaskResult(task_id=i.task.id, role=i.task.role, status=TaskStatus(out.status), summary=out.summary,
                        outputs=out.outputs, cost_usd=cost, session_id=res.session_id)

    problems = await asyncio.to_thread(guardrails.check, i.task, result, branch=i.branch,
                                       video_id=i.deliverable.video_id, store=store)
    if problems:
        out, res = await attempt(guardrails.feedback(problems) + "\n\n" + _criteria(i), res.session_id or None)
        cost += res.total_cost_usd or 0.0
        result = TaskResult(task_id=i.task.id, role=i.task.role, status=TaskStatus(out.status), summary=out.summary,
                            outputs=out.outputs, cost_usd=cost, session_id=res.session_id)
        problems = await asyncio.to_thread(guardrails.check, i.task, result, branch=i.branch,
                                           video_id=i.deliverable.video_id, store=store)
        if problems:
            result.status = TaskStatus.FAILED
            result.summary = (f"{result.summary}\n\nNo pasa las comprobaciones automáticas:\n"
                              + "\n".join(f"- {p}" for p in problems))
    return result


def deterministic_checks(master: Path, spec: dict) -> list[QACheck]:
    """Mide el master (ffprobe, ebur128, blackdetect) y lo compara con su plataforma (spec_check).
    Un check por aspecto, con la medida en el detalle: el agente QA y la persona ven lo mismo."""
    from studio.gfx.composite import measure
    from studio.platforms import spec_check

    m = measure(master, blacks=True)
    shown = {"resolution": f"{m['width']}x{m['height']}", "fps": str(m["fps"]),
             "codec": f"{m['codec']} {m['pix_fmt']}", "video_bitrate": f"{m['video_mbps']} Mb/s",
             "duration": f"{m['duration_s']} s", "loudness": f"{m.get('loudness_lufs')} LUFS",
             "true_peak": f"{m.get('true_peak_dbtp')} dBTP",
             "black_frames": f"{len(m.get('black_segments', []))} tramos"}
    return [QACheck(name=k, passed=not bad, detail="; ".join(bad) or shown[k])
            for k, bad in spec_check(m, spec).items()]


def style_match(master: Path, ref_id: str, store: Any) -> QACheck:
    """Conformidad con el estilo de referencia (ADR-0012): mide el master con la MISMA función que la referencia
    y lista los desvíos. Avisa (passed=True con las cifras), no bloquea: el estilo es una guía."""
    from studio.benchmark.apply import conformance
    from studio.benchmark.library import load_meta, load_style
    from studio.benchmark.measure import measure_video
    from studio.edge.transcribe_worker import detect_scenes

    style = load_style(store, ref_id)
    if not style:
        return QACheck(name="style_match", passed=True, detail=f"la referencia {ref_id} no está analizada")
    ours = measure_video(master, None, detect_scenes(master))
    off = conformance(ours, style.get("measured") or {})
    name = load_meta(store, ref_id)["name"]
    return QACheck(name="style_match", passed=True, items=off,
                   detail=f"Se parece a «{name}»: todo dentro de tolerancia" if not off
                   else f"Se aparta de «{name}» en {len(off)} punto{'s' if len(off) > 1 else ''}")


@activity.defn
async def qa_deliverable(i: QAInput) -> QAReport:
    """QA híbrido: checks deterministas (ffprobe/ebur128) + revisión del agente QA."""
    spec = platform_spec(i.deliverable.platform)
    store = MediaStore()
    checks: list[QACheck] = []
    masters = [o for r in i.results for o in r.outputs if o.kind == "video" and o.path.endswith(".mp4")]
    with tempfile.TemporaryDirectory() as tmp:
        for ref in masters[-1:]:  # el último master producido
            local = store.get_file(ref, Path(tmp) / "master.mp4")
            checks += await asyncio.to_thread(deterministic_checks, local, spec)
            from studio.gfx.ass import lint_overlays  # grafismo ASS (propio o subido): safe zones, fuentes, CTA
            dur = float(media.probe(local)["format"].get("duration", 0)) or None
            bad = await asyncio.to_thread(lint_overlays, store, ref.path, i.branch, spec, Path(tmp), dur)
            if bad or store.exists(ref.path.rsplit(".", 1)[0] + ".recipe.json", i.branch):
                checks.append(QACheck(name="overlay_lint", passed=not bad, detail="; ".join(bad) or "ok"))
            if i.deliverable.style_reference:
                checks.append(await asyncio.to_thread(style_match, local, i.deliverable.style_reference, store))
    if not masters:
        checks.append(QACheck(name="master_present", passed=False, detail="No hay master .mp4"))

    prompt = (
        "Revisa el entregable contra plataforma, brief y marca. Usa la skill `platform-specs-qa`.\n"
        f"Checks automáticos:\n{json.dumps([c.model_dump() for c in checks], ensure_ascii=False)}\n"
        "Si hay bloqueos, pon en `retry_tasks` SOLO los ids de las tareas que hay que rehacer para resolverlos "
        f"(ids posibles: {sorted({r.task_id for r in i.results})}); el resto no se vuelve a ejecutar.\n"
        f"Entregable: {i.deliverable.model_dump_json()}\nResultados: "
        f"{json.dumps([r.model_dump(mode='json') for r in i.results], ensure_ascii=False)}"
    )
    report, _ = await run_role(Role.QA_SUPERVISOR, prompt, QAReport,
                               feed=FeedContext(campaign_id=i.campaign_id, role=Role.QA_SUPERVISOR, task_id="qa",
                                                deliverable_id=i.deliverable.id, video_id=i.deliverable.video_id))
    report.checks = checks + [c for c in report.checks if c.name not in {x.name for x in checks}]  # type: ignore[union-attr]
    report.passed = report.passed and all(c.passed for c in checks)  # type: ignore[union-attr]
    return report  # type: ignore[return-value]


@activity.defn
async def analyze_transcript_job(job: CapabilityJob) -> CapabilityResult:
    """text.semantics. params: sentences_path (silver/…/sentences.json; transcript.md al lado), vocabulary?,
    force?. Escribe semantics.json junto a ellas. Si ya existe para la misma transcripción (hash), la reutiliza."""
    from studio.models import TranscriptSemantics
    from studio.transcript.semantics import prompt, sentences_hash, validate
    from studio.transcript.view import transcript_md

    p = job.params
    sp = str(p["sentences_path"])
    if not sp.startswith("silver/") or not sp.endswith("sentences.json"):
        raise ValueError("sentences_path debe ser un sentences.json de silver")
    out_path = sp.rsplit("/", 1)[0] + "/semantics.json"
    store = MediaStore()
    with tempfile.TemporaryDirectory() as tmp:
        sents = json.loads(store.get_file(AssetRef(layer=Layer.SILVER, path=sp, branch=job.branch, kind="json"),
                                          Path(tmp) / "s.json").read_text(encoding="utf-8"))
        h = sentences_hash(sents)
        if not p.get("force") and store.exists(out_path, job.branch):
            prev = json.loads(store.get_file(AssetRef(layer=Layer.SILVER, path=out_path, branch=job.branch,
                                                      kind="json"), Path(tmp) / "prev.json").read_text("utf-8"))
            if prev.get("sentences_hash") == h:
                return CapabilityResult(job_id=job.id, capability=job.capability, provider="claude", ok=True,
                                        outputs=[AssetRef(layer=Layer.SILVER, path=out_path, branch=job.branch,
                                                          kind="json")], detail={"cached": True})
    if not sents.get("sentences"):
        raise ValueError(f"{sp} no tiene frases: no hay nada que analizar")
    raw, res = await run_role(Role.STORY_EDITOR, prompt(transcript_md(sents), list(p.get("vocabulary") or [])),
                              TranscriptSemantics,
                              feed=FeedContext(campaign_id=job.campaign_id, role=Role.STORY_EDITOR,
                                               task_id="text-semantics"))
    sem, dropped = validate(raw, sents)  # type: ignore[arg-type]
    doc = {**sem.model_dump(mode="json"), "sentences_hash": h, "sentences_path": sp,
           "source": sents.get("source", ""), "original": sents.get("original", ""), "dropped": dropped}
    ref = store.put_json(doc, out_path, job.branch)
    store.commit(job.branch, f"[text.semantics] {out_path}", {"job": job.id})
    return CapabilityResult(job_id=job.id, capability=job.capability, provider="claude", ok=True, outputs=[ref],
                            detail={"chapters": len(sem.chapters), "terms": len(sem.terms), "dropped": len(dropped),
                                    "cta": sem.cta.text if sem.cta else "", "cost_usd": res.total_cost_usd or 0})


@activity.defn
async def style_profile_job(job: CapabilityJob) -> CapabilityResult:
    """text.style (ADR-0012): la lectura de diseño de una referencia medida. params: out_dir, note?."""
    from studio.edge.benchmark_worker import style_profile

    return await style_profile(job)


ALL_ACTIVITIES = [analyze_transcript_job, style_profile_job, resolve_review_targets, route_capability,
                  prepare_campaign_branch, enrich_to_silver, promote_to_gold, plan_creative, plan_production,
                  run_task, qa_deliverable, publish_gate_to_kitsu]
