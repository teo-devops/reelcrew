"""MCP `capabilities`: operaciones de producción neutrales, ejecutadas como jobs durables.

Sustituye a llamar herramientas pesadas "en directo" desde el agente:
- La llamada MCP solo ENCOLA un job (CapabilityJobWorkflow) y espera un rato acotado.
- El job lo ejecuta un worker edge junto a la herramienta (GPU con ComfyUI, workstation con NLE).
- Si la conexión se corta, el job sigue; el agente lo recupera con `get_job`.

El agente nunca sabe si ComfyUI está en un pod, en una máquina dedicada o en la nube:
eso es config/capabilities.yaml.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from studio.integrations.templates import list_templates, template_family
from studio.jobs import run_capability
from studio.orchestrator.client import Studio
from studio.platforms import capabilities, provider_available
from studio.voice import jobs as voice_jobs
from studio.voice.library import FUNCTIONS, list_voices, load_voice
from studio.voice.script import prepare

ROLE = os.environ.get("STUDIO_AGENT_ROLE", "human")
server = MCPServer("capabilities", instructions=(
    "Operaciones de producción como jobs durables: generar imagen/vídeo/voz, previsualizar o conformar "
    "un timeline OTIO, renderizar masters. Cada tool devuelve el resultado si termina dentro de "
    "wait_s; si no, devuelve un job id: consúltalo con get_job sin relanzarlo."))


async def _run(capability: str, params: dict[str, Any], branch: str, project: str = "",
               campaign_id: str = "", provider: str | None = None, wait_s: float = 120) -> dict:
    return await run_capability(await Studio.create(), capability, params, branch=branch, project=project,
                                campaign_id=campaign_id, provider=provider, requested_by=ROLE, wait_s=wait_s)


@server.tool()
def list_capabilities() -> dict[str, Any]:
    """Capacidades, proveedor por defecto y proveedores configurados (con `paid` si facturan por uso)."""
    return {k: {"description": v["description"], "default_provider": v["default_provider"],
                "providers": {p: {"paid": bool(s.get("paid")), "templates": s.get("templates", "")}
                              for p, s in v["providers"].items() if provider_available(s)}}
            for k, v in capabilities().items()}


@server.tool()
def list_generation_templates() -> dict[str, Any]:
    """Plantillas aprobadas: familia (image/video), parámetros e implementaciones (comfyui, higgsfield)."""
    return list_templates()


@server.tool()
async def generate(template: str, params: dict[str, Any], project: str, asset_id: str, branch: str,
                   input_asset_path: str | None = None, campaign_id: str = "",
                   provider: str | None = None, wait_s: float = 120,
                   input_assets: dict[str, str] | None = None) -> dict:
    """Genera imagen, vídeo o voz con una plantilla aprobada. La familia de la plantilla decide la
    capacidad (gen.image / gen.video / gen.voice). Salidas en silver/{project}/{asset_id}/genai/{job}/.
    input_assets: {parámetro de tipo input de la plantilla: ruta lakeFS} (para la voz usa `voiceover`).

    provider: déjalo vacío salvo que el brief o la persona pidan uno (p.ej. "higgsfield"); entonces se
    usa la preferencia de la campaña, la del rol o la de la plantilla, y si no la GPU propia."""
    family = template_family(template)
    return await _run(f"gen.{family}", {"template": template, "params": params, "asset_id": asset_id,
                                        "input_asset_path": input_asset_path, "input_assets": input_assets or {}},
                      branch, project, campaign_id, provider, wait_s)


@server.tool()
def voice_library() -> dict[str, Any]:
    """Voces registradas (con consentimiento) que se pueden usar en locuciones."""
    out: dict[str, Any] = {}
    for vid in list_voices(_store()):
        try:
            v = load_voice(vid, _store())
            out[vid] = {"version": v.version, "display_name": v.display_name, "accent": v.accent,
                        "owner": v.owner, "lexicon_terms": sorted(v.lexicon)}
        except (PermissionError, KeyError, ValueError) as e:
            out[vid] = {"error": str(e)}
    return out


@server.tool()
def prepare_voiceover(script: str, voice_id: str = "", max_seconds: float = 30, language: str = "") -> dict[str, Any]:
    """Prepara un guion para locución SIN generar nada: números/siglas a palabras en el idioma de la voz
    (es / en; `language` lo fuerza si no hay voz), léxico de la voz y bloques de <= max_seconds cortados en
    final de frase. Revisa el resultado antes de `voiceover`."""
    voice = load_voice(voice_id, _store()) if voice_id else None
    blocks = prepare(script, voice.lexicon if voice else {}, max_seconds,
                     language=language or (voice.language if voice else "es"))
    return {"blocks": [b.model_dump() for b in blocks],
            "total_est_seconds": round(sum(b.est_seconds for b in blocks), 1)}


@server.tool()
async def voiceover(text: str, voice_id: str, video_id: str, index: int, function: str, project: str,
                    asset_id: str, branch: str, source_audio_path: str | None = None, seed: int | None = None,
                    campaign_id: str = "", provider: str | None = None, wait_s: float = 180) -> dict:
    """Genera UN bloque de voz en off con una voz de la biblioteca (capacidad gen.voice).

    text: un bloque ya preparado con `prepare_voiceover` (<= 30 s).
    function: hook | desarrollo | cierre (decide el preset de expresividad).
    index: número del bloque en el vídeo (nombra el fichero <video_id>_clip_<NN>_<function>).
    source_audio_path: locución guía grabada (ruta lakeFS). Si se da, se conserva su interpretación y solo
      se cambia el timbre; `text` queda como referencia para el QA.
    La semilla por defecto es la misma para todos los bloques del vídeo: no la cambies salvo para regenerar."""
    if function not in FUNCTIONS:
        raise ValueError(f"function debe ser una de {list(FUNCTIONS)}")
    profile = load_voice(voice_id, _store())
    spec = (voice_jobs.convert_job(profile, source_audio_path, video_id=video_id, index=index, function=function)
            if source_audio_path else
            voice_jobs.tts_job(profile, text, video_id=video_id, index=index, function=function, seed=seed))
    res = await _run("gen.voice", {**spec, "asset_id": asset_id, "input_asset_path": None,
                                   "voice": {"voice_id": voice_id, "version": profile.version, "text": text}},
                     branch, project, campaign_id, provider, wait_s)
    return res


@server.tool()
async def qa_voice(audio_path: str, text: str, branch: str, voice_id: str = "", wait_s: float = 300) -> dict:
    """Mide un bloque de voz contra su texto (capacidad qa.voice): WER, silencios largos, duración y loudness.
    Pasa con WER <= 5 % y sin silencios de más de 1.2 s. Usa el léxico de la voz si das voice_id."""
    lexicon, language = {}, "es"
    if voice_id:
        profile = load_voice(voice_id, _store())
        lexicon, language = profile.lexicon, profile.language
    return await _run("qa.voice", {"audio_path": audio_path, "text": text, "lexicon": lexicon, "language": language},
                      branch, wait_s=wait_s)


@server.tool()
async def voice_batch(voice_id: str, text: str, function: str = "desarrollo", seeds: list[int] | None = None,
                      grid: dict[str, list[float]] | None = None) -> dict:
    """Lote A/B en el laboratorio de voz (tu rama playground): el texto con cada combinación de la rejilla
    (exaggeration, cfg_weight, temperature) y cada semilla, máx. 12 takes; cada take se genera y se MIDE.
    Úsalo con el bloque más difícil del guion antes de locutar el vídeo entero. Consulta con `voice_take`."""
    from studio.voice.lab import build_batch
    from studio.voice.takes import BatchRequest

    inp = build_batch(_store(), BatchRequest(voice_id=voice_id, version=0, text=text, function=function,
                                             seeds=seeds or [4242], grid=grid or {}), ROLE)
    wid = await (await Studio.create()).start_voice_batch(inp)
    return {"batch_id": inp.batch_id, "workflow_id": wid, "takes": len(inp.takes), "branch": inp.branch}


@server.tool()
async def voice_take(voice_id: str, batch_id: str) -> dict:
    """Estado y medidas de los takes de un lote A/B (audio_path, WER, silencios, LUFS). Elige el take que pase
    el QA con mejor duración y propón su combinación como preset a la persona; no publiques versiones tú."""
    return await (await Studio.create()).voice_batch(voice_id, batch_id)


def _store():  # noqa: ANN202 - import diferido: el servidor arranca sin lakeFS para listar herramientas
    from studio.medallion.store import MediaStore
    return MediaStore()


@server.tool()
async def preview_timeline(otio_path: str, branch: str, platform: str, out_path: str,
                           wait_s: float = 300) -> dict:
    """Renderiza un borrador mp4 de un timeline OTIO a partir de proxies (sin NLE).
    out_path: ruta silver destino, p.ej. silver/{campaign}/{video_id}/{deliverable}/preview_v1.mp4"""
    return await _run("timeline.preview", {"otio_path": otio_path, "platform": platform, "out_path": out_path},
                      branch, wait_s=wait_s)


@server.tool()
async def conform_timeline(otio_path: str, branch: str, platform: str, out_path: str = "",
                           nle_project: str = "", timeline_name: str = "", provider: str | None = None,
                           wait_s: float = 600) -> dict:
    """Materializa un timeline OTIO para el acabado.
    Sin NLE (por defecto, proveedor ffmpeg): intermedio desde los ORIGINALES con las pistas de audio del OTIO
    mezcladas (voz, música; ganancia en metadata studio.gain_db) en out_path, p.ej.
    silver/{campaign}/{video_id}/{deliverable}/conform_v1.mp4. Ese fichero es la base de render_master_overlay.
    Con Resolve habilitado: nle_project + timeline_name (proyecto y timeline en la NLE)."""
    params = {"otio_path": otio_path, "platform": platform, "out_path": out_path,
              "nle_project": nle_project, "timeline_name": timeline_name}
    return await _run("timeline.conform", {k: v for k, v in params.items() if v}, branch, provider=provider,
                      wait_s=wait_s)


@server.tool()
async def render_master(nle_project: str, timeline_name: str, platform: str, out_path: str, branch: str,
                        provider: str | None = None, wait_s: float = 600) -> dict:
    """Renderiza el master de una timeline con el preset de plataforma y lo sube a out_path (silver)."""
    return await _run("render.master", {"nle_project": nle_project, "timeline_name": timeline_name,
                                        "platform": platform, "out_path": out_path},
                      branch, provider=provider, wait_s=wait_s)


@server.tool()
async def extract_frame(asset_path: str, times_s: list[float], out_dir: str, branch: str,
                        wait_s: float = 120) -> dict:
    """Fotogramas (PNG, tamaño original) de un vídeo del material en los segundos pedidos (máx. 12).
    out_dir: carpeta silver, p.ej. silver/{campaign}/{video_id}/{deliverable}/frames. Úsalos como input_image de una
    plantilla imagen -> vídeo (ltx_i2v) para rehacer o animar ese plano, o como base de la portada."""
    return await _run("media.frame", {"asset_path": asset_path, "times_s": times_s, "out_dir": out_dir},
                      branch, wait_s=wait_s)


@server.tool()
async def transcribe(asset_path: str, out_dir: str, branch: str, language: str = "es", scenes: bool = True,
                     wait_s: float = 600, vocabulary: list[str] | None = None, brand: str = "") -> dict:
    """Transcribe un vídeo/audio del material (faster-whisper, timestamps por palabra) y detecta sus cortes de
    plano. out_dir: carpeta silver del asset, p.ej. silver/{campaign}/{video_id}/{asset_id}; ahí deja
    transcript.json, scenes.json, sentences.json y transcript.md (la vista para leer y montar por frases).
    vocabulary / brand ("id@versión"): nombres, productos y jerga que Whisper debe acertar.
    Al empezar una campaña la plataforma ya lo hace con el material: úsalo para material nuevo.
    Puede tardar minutos: si devuelve un job id, consúltalo con get_job."""
    return await _run("media.transcribe", {"asset_path": asset_path, "out_dir": out_dir, "language": language,
                                           "scenes": scenes, "vocabulary": vocabulary or [],
                                           **({"brand": brand} if brand else {})}, branch, wait_s=wait_s)


@server.tool()
async def analyze_transcript(sentences_path: str, branch: str, vocabulary: list[str] | None = None,
                             force: bool = False, wait_s: float = 300) -> dict:
    """Capa semántica de una transcripción (text.semantics): capítulos con titular e icono, términos por clase
    (tech, slang, emphasis, negative, positive), grafía canónica de nombres, ganchos (ids de frase) y el CTA hablado,
    en semantics.json junto a sentences.json. Lo que no se dice tal cual se descarta. Cacheado: repetirlo sobre la
    misma transcripción es gratis (force=True rehace). Úsalo sobre la transcripción del conform antes del grafismo."""
    return await _run("text.semantics", {"sentences_path": sentences_path, "vocabulary": vocabulary or [],
                                         "force": force}, branch, wait_s=wait_s)


@server.tool()
def lint_overlay(overlay_path: str, platform: str, branch: str, base_duration_s: float = 0,
                 spoken_cta: str = "") -> dict[str, Any]:
    """Revisa un overlay ASS (hecho fuera o generado) contra una plataforma ANTES de quemarlo: texto dentro de las
    zonas que tapa la interfaz de la red, fuentes que no están instaladas, eventos que acaban después de la base,
    aspecto de PlayRes, el CTA rotulado frente al hablado (spoken_cta, de semantics.json) y palabras escritas de
    varias formas. problems = arreglar; warnings = revisar."""
    from studio.gfx.ass import lint
    from studio.medallion.layers import layer_of
    from studio.models import AssetRef
    from studio.platforms import platform_spec

    store = _store()
    with tempfile.TemporaryDirectory() as tmp:
        f = store.get_file(AssetRef(layer=layer_of(overlay_path), path=overlay_path, branch=branch),
                           Path(tmp) / "o.ass")
        return lint(f.read_text(encoding="utf-8-sig"), platform_spec(platform),
                    base_duration=base_duration_s or None, spoken_cta=spoken_cta)


@server.tool()
async def analyze_reference(video_path: str, ref_id: str, note: str = "", language: str = "",
                            wait_s: float = 5) -> dict[str, Any]:
    """Analiza un vídeo de referencia (ADR-0012): mide ritmo, habla, subtítulos y rótulos, punch-ins, transiciones,
    color y audio, y lee su línea de diseño y gráfica. video_path: el vídeo en bronze/_references/{ref_id}/.
    Tarda minutos: devuelve el id del workflow; el resultado queda en silver/_references/{ref_id}/STYLE.md."""
    from studio.orchestrator.references import reference_status, start_reference

    wid = await start_reference(ref_id, video_path, note=note, language=language, requested_by=ROLE)
    await asyncio.sleep(min(wait_s, 30))
    st = await reference_status(ref_id)
    return {"workflow_id": wid, **(st.model_dump(mode="json") if st else {"stage": "measuring"}),
            "note": "tarda minutos: consulta reference_style(ref_id) cuando stage sea done"}


@server.tool()
def reference_style(ref_id: str) -> dict[str, Any]:
    """La ficha de estilo de una referencia analizada: medidas (measured), lectura de diseño (interpreted) y el
    STYLE.md. Úsala para replicar su estructura y su lenguaje visual."""
    from studio.benchmark.library import load_style, load_style_md

    store = _store()
    style = load_style(store, ref_id)
    if style is None:
        return {"ref_id": ref_id, "analyzed": False}
    return {**style, "analyzed": True, "style_md": load_style_md(store, ref_id)}


@server.tool()
def compare_references(ref_ids: list[str], title: str) -> dict[str, Any]:
    """Benchmark de varias referencias analizadas (un creador, un competidor…): por medida, media, rango y
    dispersión; lo que comparten y lo que les distingue. Deja BENCHMARK.md en silver/_benchmarks/{title}."""
    from studio.benchmark.compare import save_benchmark

    return save_benchmark(_store(), ref_ids, title)


@server.tool()
def edit_from_sentences(picks: list[dict[str, Any]], out_path: str, branch: str, name: str = "montaje",
                        trim_fillers: bool = True, max_pause_s: float = 0.3) -> dict[str, Any]:
    """Monta por frases (edición tipo transcript): devuelve un timeline OTIO sin calcular un solo timecode.
    picks, en el orden del montaje: [{"sentences": "silver/…/{asset}/sentences.json", "ids": ["s003-s006", "s009"],
    "trim_fillers": true?}]. Lee los ids en transcript.md. Con trim_fillers quita muletillas y falsos arranques;
    una pausa mayor que max_pause_s parte el clip (no entra en el montaje). Cada clip apunta al proxy y lleva el
    original (el conform usa el original). Guarda el .otio en out_path (silver) y devuelve su resumen."""
    from studio.medallion.layers import layer_of
    from studio.models import AssetRef
    from studio.timeline.otio_tools import build, dumps, summarize
    from studio.transcript.view import clips_for

    if not out_path.startswith("silver/") or not out_path.endswith(".otio"):
        raise ValueError("out_path debe ser un .otio en silver/")
    store = _store()
    cuts: list[dict[str, Any]] = []
    fps = 0.0
    with tempfile.TemporaryDirectory() as tmp:
        for n, pick in enumerate(picks):
            sp = str(pick["sentences"])
            sents = json.loads(store.get_file(AssetRef(layer=layer_of(sp), path=sp, branch=branch),
                                              Path(tmp) / f"s{n}.json").read_text(encoding="utf-8"))
            if not fps:
                fps = _asset_fps(store, sp.rsplit("/", 1)[0] + "/probe.json", branch, Path(tmp))
            proxy, original = sents.get("source", ""), sents.get("original", "")
            if not proxy:
                raise ValueError(f"{sp} no dice de qué vídeo sale (campo source)")
            ids = list(pick["ids"])
            for c in clips_for(sents, ids, trim_fillers=bool(pick.get("trim_fillers", trim_fillers)),
                               max_pause_s=max_pause_s):
                cuts.append({"path": proxy, "source": original or None, "in_s": c["in_s"], "dur_s": c["dur_s"],
                             "name": f"{Path(proxy).parent.name}:{','.join(ids)}"})
    if not cuts:
        raise ValueError("Ninguna frase elegida tiene palabras que montar")
    tl = build(name, fps or 30, cuts)
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "edit.otio"
        f.write_text(dumps(tl), encoding="utf-8")
        store.put_file(f, out_path, branch, "timeline")
    store.commit(branch, f"[{ROLE}] montaje por frases {out_path}", {"clips": str(len(cuts))})
    return {"otio_path": out_path, "fps": fps or 30, **summarize(tl)}


def _asset_fps(store: Any, probe_path: str, branch: str, tmp: Path) -> float:
    """fps del vídeo según el probe.json que deja el enriquecimiento junto al proxy (0 si no está)."""
    from studio.medallion.layers import layer_of
    from studio.models import AssetRef

    if not store.exists(probe_path, branch):
        return 0.0
    probe = json.loads(store.get_file(AssetRef(layer=layer_of(probe_path), path=probe_path, branch=branch),
                                      tmp / "probe.json").read_text(encoding="utf-8"))
    v = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), {})
    num, _, den = str(v.get("r_frame_rate", "0/1")).partition("/")
    return round(float(num) / float(den or 1), 3) if float(den or 1) else 0.0


@server.tool()
async def color_check(shots: list[dict[str, Any]], out_dir: str, branch: str, look_path: str = "",
                      look: dict[str, Any] | None = None, wait_s: float = 180) -> dict:
    """Mide el color de planos antes/después de aplicar un look, con el MISMO filtro que el master.
    shots: [{asset_path, t_s}] en el orden del montaje (máx. 12). Usa el ORIGINAL de bronze de cada clip
    (metadata.studio.source del OTIO): el proxy está reducido y comprimido y falsea la medida y los stills.
    look_path: tu look_v{n}.json en silver (o look inline {"lut", "eq"}); sin look mide solo el original.
    out_dir: p.ej. silver/{campaign}/{video_id}/{deliverable}/color — ahí quedan los stills before_/after_.
    Devuelve por plano: luma (p0.5/p99.5/media), % altas quemadas / negros aplastados, saturación global y
    del magenta, tono de piel (grados de matiz) y, en summary, el cambio % de saturación y magenta, el
    desplazamiento del tono de piel y la continuidad entre planos consecutivos (delta_e CIE76, exposure_stops)."""
    params: dict[str, Any] = {"shots": shots, "out_dir": out_dir}
    if look_path:
        params["look_path"] = look_path
    if look:
        params["look"] = look
    return await _run("media.color", params, branch, wait_s=wait_s)


# ---------------------------------------------------------------- grafismo (gfx.overlay)
@server.tool()
def list_overlay_templates() -> dict[str, Any]:
    """Plantillas de grafismo aprobadas (workflows/reelkit, workflows/hyperframes): motor, descripción y
    parámetros. Rellena parámetros; no edites paneles desde un job."""
    from studio.gfx.templates import list_overlay_templates as _list
    return _list()


@server.tool()
def plan_overlay(template: str, params: dict[str, Any], transcript_path: str, base_path: str, branch: str,
                 out_path: str, duration_s: float | None = None, otio_path: str = "", style_reference: str = "",
                 platform: str = "instagram_reels") -> dict[str, Any]:
    """Crea el plan de un overlay (segmentos 1/3-3/3, cues por palabra, golpes de subtítulo) desde la
    transcripción de silver y lo guarda en out_path (silver/{campaign}/{video_id}/{deliverable}/gfx/plan_v{n}.json),
    con su .srt al lado. Determinista y rápido: no renderiza. Un cue sin palabra falla con el motivo.
    duration_s: duración de la base si la transcripción no la trae.
    Cortes del montaje (`params.cuts`, para que un golpe de subtítulo no junte dos planos): si no los pasas, se
    sacan solos del OTIO (`otio_path` o, si no, el .otio más reciente del entregable).
    style_reference (id de una referencia analizada, ADR-0012): el subtítulo toma su banda, tamaño, mayúsculas,
    palabras por golpe y animación, ya dentro de las safe zones de `platform` (lo usa el motor `ass`)."""
    from studio.gfx.plan import make_plan, srt, summary
    from studio.medallion.layers import layer_of
    from studio.models import AssetRef

    store = _store()
    with tempfile.TemporaryDirectory() as tmp:
        tpath = store.get_file(AssetRef(layer=layer_of(transcript_path), path=transcript_path, branch=branch),
                               Path(tmp) / "transcript.json")
        transcript = json.loads(tpath.read_text(encoding="utf-8"))
        sem_path = transcript_path.rsplit("/", 1)[0] + "/semantics.json"
        semantics = None
        if store.exists(sem_path, branch):      # capa semántica de esta transcripción (analyze_transcript)
            semantics = json.loads(store.get_file(AssetRef(layer=layer_of(sem_path), path=sem_path, branch=branch),
                                                  Path(tmp) / "semantics.json").read_text(encoding="utf-8"))
        params = dict(params)
        if style_reference and "style" not in params:
            from studio.benchmark.apply import style_to_params
            from studio.benchmark.library import load_style
            from studio.platforms import platform_spec

            style = load_style(store, style_reference)
            if style is None:
                raise ValueError(f"La referencia {style_reference} no está analizada (analyze_reference)")
            params["style"] = style_to_params(style, platform_spec(platform))
        cuts_from = ""
        if "cuts" not in params:
            from studio.timeline.otio_tools import cut_times, loads
            if not otio_path:      # el montaje más reciente del entregable (out_path = …/{entregable}/gfx/plan.json)
                ddir = str(Path(out_path).parent.parent)
                otio_path = max((p for p in store.list(f"{ddir}/", branch) if p.endswith(".otio")),
                                key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p)],
                                default="")
            if otio_path:
                o = store.get_file(AssetRef(layer=layer_of(otio_path), path=otio_path, branch=branch),
                                   Path(tmp) / "edit.otio")
                params["cuts"], cuts_from = cut_times(loads(o.read_text(encoding="utf-8"))), otio_path
    plan = make_plan(template, params, transcript, duration_s,
                     sources={"transcript": transcript_path, "base": base_path,
                              **({"semantics": sem_path} if semantics else {})}, semantics=semantics)
    store.put_json(plan, out_path, branch)
    srt_path = out_path.rsplit(".", 1)[0] + ".srt"
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "captions.srt"
        f.write_text(srt(plan), encoding="utf-8")
        store.put_file(f, srt_path, branch, "other")
    store.commit(branch, f"[{ROLE}] plan de grafismo {out_path}", {"template": template})
    return {**summary(plan), "plan_path": out_path, "srt_path": srt_path,
            **({"semantics_from": sem_path} if semantics else {}),
            **({"cuts_from": cuts_from, "cuts": params["cuts"]} if cuts_from else {})}


@server.tool()
async def overlay_stills(plan_path: str, base_path: str, times: list[float], branch: str, out_path: str,
                         wait_s: float = 180) -> dict:
    """Hoja de contacto: un fotograma por tiempo con el overlay compuesto sobre la base (PNG en out_path).
    Es lo que se revisa en el gate de storyboard: compruébala antes de render_overlay."""
    return await _run("gfx.overlay", {"mode": "stills", "plan_path": plan_path, "base_path": base_path,
                                      "times": times, "out_path": out_path}, branch, wait_s=wait_s)


@server.tool()
def brand_kits(kit_id: str = "", version: int = 0) -> dict[str, Any]:
    """Brand kits. Sin kit_id: lista (id, nombre, última versión). Con kit_id: el kit (colores por rol,
    tipografías, movimiento, overlay, audio, generación, anclas de consistencia) y su contraste medido.
    Usa SIEMPRE el kit y la versión fijados en el brief (brand + brand_version)."""
    from studio.brand.library import list_kits, load_kit, versions
    from studio.brand.validate import check

    store = _store()
    if not kit_id:
        return {k: {"name": load_kit(k, None, store).name, "versions": versions(store, k)} for k in list_kits(store)}
    kit = load_kit(kit_id, version or None, store)
    return {**kit.model_dump(mode="json"), "checks": check(kit)}


@server.tool()
def brand_css(kit_id: str, version: int = 0) -> str:
    """Variables CSS del kit (--brand-color-*, --brand-font-*, --brand-motion-*) para plantillas HTML.
    El worker de grafismo HTML lo inyecta solo si pasas brand a render_overlay."""
    from studio.brand.css import brand_css as css
    from studio.brand.library import load_kit
    return css(load_kit(kit_id, version or None, _store()))


@server.tool()
async def render_overlay(plan_path: str, branch: str, out_path: str, format: str = "mov",
                         provider: str | None = None, project: str = "", wait_s: float = 600,
                         brand: str = "", platform: str = "", fps: float = 0) -> dict:
    """Renderiza el overlay con alfa (gfx.overlay): mov = QuickTime Animation (lo lee la NLE), webm = VP9.
    provider: vacío = reelkit (plan_path, el kit va en params.brand del plan); "hyperframes" = proyecto
    HyperFrames en `project`. brand: "id@versión" del brief para inyectar brand.css en HyperFrames.
    provider "ass": subtítulo palabra a palabra con color por clase de término, una pastilla por capítulo y el CTA
    hablado, desde el mismo plan (mejor con semantics.json); sale ya revisado por su lint. Se pasa a
    render_master_overlay como un overlay más ({"path": "….ass", "start": 0}).
    platform: dibuja a la resolución de entrega de esa plataforma (p. ej. 1440x2560 en Instagram) en vez de
    reescalar después; fps: el del master (el de la fuente) para que la animación no vaya a saltos."""
    params: dict[str, Any] = {"plan_path": plan_path, "out_path": out_path, "format": format,
                              **({"platform": platform} if platform else {}), **({"fps": fps} if fps else {})}
    if provider == "ass":     # .ass (texto que el master quema con libass): out_path termina en .ass
        params = {"plan_path": plan_path, "out_path": out_path, "platform": platform or "instagram_reels"}
    if provider == "hyperframes":
        params = {"project": project, "out_path": out_path, "format": format, **({"brand": brand} if brand else {})}
    return await _run("gfx.overlay", params, branch, provider=provider, wait_s=wait_s)


@server.tool()
async def render_master_overlay(base_path: str, overlays: list[dict[str, Any]], platform: str, out_path: str,
                                branch: str, look_path: str = "", wait_s: float = 900) -> dict:
    """Master sin NLE (render.master, proveedor ffmpeg): base + overlays [{path, start}] con alfa, una sola
    compresión, preset y loudness de la plataforma (dos pasadas). Devuelve medidas.
    - overlay_on_base: base = el vídeo montado que se subió (intacto); sin look.
    - Acabado sin NLE: base = salida de conform_timeline; look_path = look_v1.json del colorist en silver
      ({"lut": ruta .cube, "eq": {contrast, saturation, gamma, brightness}})."""
    params: dict[str, Any] = {"base_path": base_path, "overlays": overlays, "platform": platform,
                              "out_path": out_path}
    if look_path:
        params["look_path"] = look_path
    return await _run("render.master", params, branch, provider="ffmpeg", wait_s=wait_s)


@server.tool()
async def get_job(job_id: str, wait_s: float = 60) -> dict:
    """Estado/resultado de un job lanzado antes. No relances el job: consulta aquí."""
    return await (await Studio.create()).get_job(job_id, wait_s)


def main() -> None:
    server.run(os.environ.get("MCP_TRANSPORT", "stdio"))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
