"""Benchmark de estilo (ADR-0012): las medidas, sobre casos cuya respuesta se conoce de antemano."""

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from studio.benchmark.measure import (
    classify_transition,
    is_subtitle,
    keyframe_times,
    palette,
    rhythm,
    speech,
    text_events,
)

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="necesita ffmpeg")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def test_rhythm_from_cuts():
    r = rhythm([1.5, 3.0, 4.5], 6.0)
    assert r["shots"] == 4 and r["asl_s"] == 1.5 and r["cuts_per_min"] == 30.0
    assert r["hook_cuts"] == 1 and r["cuts_per_5s"] == [3, 0]
    assert rhythm([], 10.0)["shots"] == 1


def test_speech_from_sentences():
    sents = {"sentences": [
        {"pause_before": 0.0, "words": [{"s": 0.4, "e": 0.8, "w": "Hola"},
                                        {"s": 0.9, "e": 1.3, "w": "eh", "filler": True}]},
        {"pause_before": 1.2, "words": [{"s": 3.5, "e": 4.0, "w": "rack"}]}]}
    s = speech(sents, 6.0)
    assert s["words"] == 3 and s["wpm"] == 30.0 and s["filler_ratio"] == pytest.approx(0.333, abs=0.001)
    assert s["first_word_s"] == 0.4 and s["hook_text"] == "Hola eh" and s["mean_pause_s"] == 1.2


def test_transition_classes():
    flat = [0.4] * 9
    assert classify_transition(flat, [0.0] * 3 + [0.6] + [0.0] * 4, [100.0] * 9) == "cut"
    assert classify_transition([0.4, 0.4, 0.6, 0.98, 0.6, 0.4, 0.4], [0.1] * 6, [100.0] * 7) == "flash"
    assert classify_transition([0.4, 0.3, 0.1, 0.02, 0.1, 0.3, 0.4], [0.1] * 6, [100.0] * 7) == "fade"
    assert classify_transition(flat, [0.1] * 8, [100, 100, 20, 10, 20, 100, 100, 100, 100]) == "whip"
    assert classify_transition(flat, [0.02, 0.12, 0.14, 0.15, 0.13, 0.11, 0.02, 0.01], [100.0] * 9) == "dissolve"


def test_text_events_group_frames_and_tell_subtitles_from_titles():
    def item(t, y=700):  # cada texto en su sitio: el subtítulo abajo, el rótulo arriba
        return {"text": t, "score": 0.9, "box": [[10, y], [200, y], [200, y + 40], [10, y + 40]], "h": 960, "w": 540}
    samples = [(0.0, [item("HOLA MUNDO"), item("FASE 1", 100)]), (0.33, [item("HOLA MUNDO"), item("FASE 1", 100)]),
               (0.66, [item("FASE 1", 100)]), (1.0, [item("ADIÓS")])]
    evs = text_events(samples, 1 / 3)
    assert [e["text"] for e in evs] == ["FASE 1", "HOLA MUNDO", "ADIÓS"]      # por tiempo y de arriba abajo
    assert evs[0]["end"] == pytest.approx(1.0, abs=0.01)
    words = [{"s": 0.1, "e": 0.4, "w": "hola"}, {"s": 0.45, "e": 0.8, "w": "mundo"}]
    assert is_subtitle(evs[1], words) and not is_subtitle(evs[0], words)


def test_palette_finds_the_dominant_colours():
    red = np.zeros((64, 64, 3), np.uint8)
    red[..., 0] = 230
    blue = np.zeros((64, 64, 3), np.uint8)
    blue[..., 2] = 220
    pal = palette([red, red, red, blue], k=2)
    assert pal[0]["hex"] == "#E60000" and pal[0]["share"] == pytest.approx(0.75, abs=0.02)


def test_keyframes_cover_hook_shots_and_titles():
    ts = keyframe_times({"text": {"title_events": [{"t": 7.0}]}}, [4.0, 8.0], 12.0)
    assert ts[:7] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0] and 6.0 in ts and 7.2 in ts and 10.0 in ts
    assert len(keyframe_times({}, [i * 0.2 for i in range(1, 400)], 80.0, cap=60)) == 60


def _synthetic(tmp: Path) -> Path:
    """4 planos de 1,5 s (fuentes distintas), un rótulo fijo arriba y un subtítulo abajo, 540x960 a 30 fps."""
    srcs = ["testsrc2", "smptehdbars", "testsrc", "rgbtestsrc"]
    segs = []
    for i, s in enumerate(srcs):
        seg = tmp / f"s{i}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{s}=size=540x960:rate=30:duration=1.5",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(seg)], check=True)
        segs.append(seg)
    lst = tmp / "l.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in segs))
    joined = tmp / "j.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(joined)], check=True)
    out = tmp / "ref.mp4"
    draw = (f"drawtext=fontfile={FONT}:text='FASE UNO':fontsize=56:fontcolor=white:box=1:boxcolor=black:"
            f"x=(w-tw)/2:y=120,"
            f"drawtext=fontfile={FONT}:text='HOLA MUNDO':fontsize=60:fontcolor=yellow:box=1:boxcolor=black:"
            f"x=(w-tw)/2:y=h*0.72:enable='lt(t,3)'")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(joined), "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=6", "-vf", draw, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


@ffmpeg
def test_measure_video_on_a_known_reference(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("rapidocr_onnxruntime")
    if not Path(FONT).exists():
        pytest.skip("sin DejaVu Sans Bold")
    from studio.benchmark.measure import measure_video
    from studio.edge.transcribe_worker import detect_scenes

    ref = _synthetic(tmp_path)
    scenes = detect_scenes(ref)
    words = [{"s": 0.2, "e": 0.6, "w": "Hola"}, {"s": 0.7, "e": 1.1, "w": "mundo"}]
    m = measure_video(ref, {"sentences": [{"pause_before": 0, "words": words}]}, scenes)
    assert not m["errors"], m["errors"]
    assert m["rhythm"]["shots"] == 4 and m["rhythm"]["asl_s"] == pytest.approx(1.5, abs=0.1)
    subs, titles = m["text"]["subtitles"], m["text"]["titles"]
    assert subs["count"] >= 1 and subs["band_y"] == pytest.approx(0.75, abs=0.05) and subs["uppercase"] == 1.0
    assert titles["count"] >= 1 and titles["band_y"] < 0.2
    assert m["transitions"]["share"].get("cut", 0) >= 0.66
    assert m["color"]["palette"] and m["audio"]["has_audio"]


@ffmpeg
def test_punch_in_is_detected(tmp_path):
    pytest.importorskip("cv2")
    from studio.benchmark.measure import motion

    still = tmp_path / "still.png"                 # misma imagen: el único cambio es el salto de escala
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=540x960", "-frames:v", "1",
                    str(still)], check=True)
    clip = tmp_path / "zoom.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "1", "-i", str(still), "-loop", "1", "-t", "1",
                    "-i", str(still), "-filter_complex",
                    "[0:v]format=yuv420p,setsar=1[a];[1:v]crop=iw/1.12:ih/1.12,scale=540:960,format=yuv420p,"
                    "setsar=1[z];[a][z]concat=n=2:v=1:a=0,fps=30",
                    "-c:v", "libx264", str(clip)], check=True)
    mv = motion(clip, [], 2.0)
    assert mv["punch_ins"] >= 1 and mv["mean_punch_scale"] == pytest.approx(1.12, abs=0.03)


MEASURES = {"format": {"width": 1080, "height": 1920, "fps": 30.0, "duration": 30.0},
            "rhythm": {"shots": 20, "asl_s": 1.5, "median_shot_s": 1.4, "cuts_per_min": 38.0, "hook_cuts": 2},
            "speech": {"wpm": 180.0, "filler_ratio": 0.01, "first_word_s": 0.1, "hook_text": "Esto no lo sabías"},
            "text": {"subtitles": {"count": 40, "band_y": 0.62, "uppercase": 1.0, "words_per_hit": 2.0},
                     "titles": {"count": 3, "band_y": 0.12, "examples": ["FASE 1"]}},
            "motion": {"punch_ins": 6, "punch_ins_per_min": 12.0}, "transitions": {"share": {"cut": 0.9, "flash": 0.1}},
            "color": {"palette": [{"hex": "#111111", "share": 0.5}]}, "audio": {"music_bed": True}}


def test_style_doc_numbers_come_only_from_measures():
    from studio.benchmark.profile import prompt, style_doc, style_md
    from studio.models import StyleProfile

    claimed = {"summary": "Reel didáctico rápido", "tone": "cercano", "energy": "high", "asl_s": 0.5,
               "graphic_elements": [{"kind": "pill", "description": "titular arriba", "position": "top"}],
               "moves_to_steal": ["punch-in en cada palabra clave"]}
    prof = StyleProfile.model_validate(claimed).model_dump(mode="json")
    assert "asl_s" not in prof                                  # el modelo no tiene dónde poner cifras
    doc = style_doc("ref1", MEASURES, prof, ["silver/_references/ref1/sheets/sheet_01.jpg"])
    md = style_md(doc)
    assert "ASL 1.5 s" in md and "**pill** (top" in md and "punch-in en cada palabra clave" in md
    pr = prompt(MEASURES, "s001 [0.00–1.00] Hola", [Path("/x/sheet_01.jpg")], note="creador de tecnología")
    assert "/x/sheet_01.jpg" in pr and "ASL 1.5 s" in pr and "creador de tecnología" in pr


@ffmpeg
def test_contact_sheets_tile_frames_with_time(tmp_path):
    pytest.importorskip("PIL")
    from studio.benchmark.profile import contact_sheets

    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=540x960:rate=30:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
    sheets = contact_sheets(clip, [i * 0.4 for i in range(10)], tmp_path / "s")
    assert len(sheets) == 2 and all(p.exists() and p.stat().st_size > 1000 for p in sheets)


def test_style_profile_activity_writes_style_and_cleans_up(monkeypatch, tmp_path):
    import asyncio
    import json

    from temporalio.testing import ActivityEnvironment

    from studio.edge import benchmark_worker as bw
    from studio.models import CapabilityJob, StyleProfile

    out = "silver/_references/ref1"
    files = {f"{out}/measures.json": json.dumps(MEASURES), f"{out}/transcript.md": "s001 [0.00–1.00] Hola",
             f"{out}/sheets/sheet_01.jpg": "jpg"}
    seen = {}

    class Store:
        def get_file(self, ref, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(files[ref.path])
            return dest

        def list(self, prefix, branch, limit=1000):
            return [p for p in files if p.startswith(prefix)]

        def put_json(self, data, path, branch):
            from studio.models import AssetRef
            files[path] = json.dumps(data)
            return AssetRef(layer="silver", path=path, branch=branch, kind="json")

        def put_file(self, local, path, branch, kind="video", meta=None):
            from studio.models import AssetRef
            files[path] = Path(local).read_text()
            return AssetRef(layer="silver", path=path, branch=branch, kind=kind)

        def commit(self, *a, **k):
            return "c"

    class Res:
        total_cost_usd = 0.2

    async def fake_role(role, prompt, model, feed=None):
        seen["prompt"], seen["role"] = prompt, role
        seen["sheet_exists"] = any(Path(x.strip("- ")).exists() for x in prompt.splitlines() if x.endswith(".jpg"))
        return StyleProfile(summary="rápido", tone="hype", energy="high"), Res()

    monkeypatch.setattr(bw, "MediaStore", lambda: Store())
    monkeypatch.setattr("studio.agents.runtime.run_role", fake_role)
    monkeypatch.setattr(bw, "get_settings", lambda: type("S", (), {"repo_root": tmp_path})())
    job = CapabilityJob(id="j", capability="text.style", branch="main", params={"out_dir": out})
    r = asyncio.run(ActivityEnvironment().run(bw.style_profile, job))
    doc = json.loads(files[f"{out}/style.json"])
    assert seen["role"] == "creative-director" and seen["sheet_exists"]          # el agente puede leer las hojas
    assert doc["measured"]["rhythm"]["asl_s"] == 1.5 and doc["interpreted"]["tone"] == "hype"
    assert f"{out}/STYLE.md" in files and r.detail["summary"] == "rápido"
    assert not (tmp_path / ".work" / "benchmark" / "ref1").exists()                # limpia lo que dejó para leer


def test_reference_workflow_measures_then_reads(monkeypatch):
    import asyncio
    import uuid

    from temporalio import activity
    from temporalio.contrib.pydantic import pydantic_data_converter
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from studio.models import CapabilityJob, CapabilityResult
    from studio.orchestrator import activities as real
    from studio.orchestrator.references import ReferenceInput, ReferenceWorkflow
    from studio.orchestrator.workflows import CapabilityJobWorkflow

    order = []

    @activity.defn(name="measure_reference_job")
    async def fm(job: CapabilityJob) -> CapabilityResult:
        order.append("measure")
        return CapabilityResult(job_id=job.id, capability=job.capability, provider="local", ok=True,
                                detail={"asl_s": 1.5})

    @activity.defn(name="style_profile_job")
    async def fs(job: CapabilityJob) -> CapabilityResult:
        order.append("style")
        return CapabilityResult(job_id=job.id, capability=job.capability, provider="claude", ok=True,
                                detail={"summary": "rápido"})

    async def go():
        from studio.orchestrator.worker import _warm_config
        _warm_config()
        async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
            ws = [Worker(env.client, task_queue=q, activities=[fm, fs, real.route_capability],
                         workflows=[ReferenceWorkflow, CapabilityJobWorkflow])
                  for q in ("studio-agents", "studio-media")]
            async with ws[0], ws[1]:
                return await env.client.execute_workflow(
                    ReferenceWorkflow.run, ReferenceInput(ref_id="r1", video_path="bronze/_references/r1/v.mp4",
                                                          out_dir="silver/_references/r1"),
                    id=f"ref-{uuid.uuid4().hex[:6]}", task_queue="studio-agents")
    st = asyncio.run(go())
    assert order == ["measure", "style"] and st.stage == "done" and st.style["summary"] == "rápido"


def _style(ref, asl, band, wph, upper=1.0, wpm=170.0, punch=6.0, kinds=("pill",)):
    return {"ref_id": ref, "measured": {
        "rhythm": {"asl_s": asl, "cuts_per_min": 60 / asl, "hook_cuts": 2},
        "speech": {"wpm": wpm}, "motion": {"punch_ins_per_min": punch},
        "text": {"subtitles": {"count": 30, "band_y": band, "text_height": 0.035, "words_per_hit": wph,
                               "uppercase": upper, "colors": ["#FFFFFF", "#FFD400"]}, "titles": {"count": 2}}},
        "interpreted": {"caption_animation": "pop", "caption_highlight": "palabra clave en amarillo",
                        "hook_pattern": "pregunta directa a cámara", "structure": ["hook", "3 tips", "CTA"],
                        "graphic_elements": [{"kind": k, "description": k} for k in kinds]}}


def test_compare_finds_what_references_share_and_what_sets_them_apart():
    from studio.benchmark.compare import benchmark_md, compare

    cmp = compare({"a": _style("a", 1.5, 0.62, 2), "b": _style("b", 1.6, 0.63, 2, punch=1.0),
                   "c": _style("c", 1.4, 0.61, 2, punch=14.0, kinds=("pill", "arrow"))})
    assert "rhythm.asl_s" in cmp["shared"] and "text.subtitles.band_y" in cmp["shared"]
    assert "motion.punch_ins_per_min" in cmp["distinct"] and cmp["common_graphic_elements"] == ["pill"]
    md = benchmark_md("Creadores tech", cmp)
    assert "| Duración media de plano | 1.5 s | 1.4 s – 1.6 s |" in md and "## Lo que les distingue" in md


def test_style_params_respect_our_safe_zones():
    from studio.benchmark.apply import style_to_params
    from studio.platforms import platform_spec

    ig = platform_spec("instagram_reels")
    low = style_to_params(_style("r", 1.5, 0.85, 2), ig)            # su subtítulo cae en la franja inferior de IG
    assert low["captions"]["y"] <= 2560 - 600 and low["adjusted"]
    ok = style_to_params(_style("r", 1.5, 0.62, 2), ig)
    assert ok["captions"]["y"] == round(0.62 * 2560) and not ok["adjusted"]
    assert ok["captions"]["uppercase"] and ok["captions"]["words_per_hit"] == 2 and "colors" not in ok["captions"]
    assert style_to_params(_style("r", 1.5, 0.62, 2), ig, brand_colors=False)["captions"]["colors"]
    assert any("plano medio ≈ 1.5 s" in c for c in ok["criteria"]) and ok["structure"] == ["hook", "3 tips", "CTA"]


def test_conformance_lists_measured_deviations():
    from studio.benchmark.apply import conformance

    ref = _style("r", 1.5, 0.62, 2)["measured"]
    assert conformance(ref, ref) == []
    ours = _style("o", 3.0, 0.75, 4, wpm=120.0, punch=0.0)["measured"]
    off = " | ".join(conformance(ours, ref))
    assert "plano medio 3.0 s" in off and "banda del subtítulo" in off and "4 palabras por golpe" in off
    assert "120 palabras por minuto" in off and "punch-ins" in off and "más lento" in off
    assert all("; " not in x for x in conformance(ours, ref))      # la web los separa por «; »


def test_ass_engine_takes_the_reference_style():
    from studio.gfx.ass import parse, plain
    from studio.gfx.ass_gen import build_ass, split_chunks

    words = [{"s": i * 0.3, "e": i * 0.3 + 0.25, "w": w} for i, w in enumerate(["Hoy", "montamos", "el", "rack"])]
    chunks = [{"text": "Hoy montamos el [k:rack]", "words": words, "show": 0.0, "hide": 1.4, "start": 0, "end": 1.15}]
    parts = split_chunks(chunks, 2)
    assert [len(c["words"]) for c in parts] == [2, 2] and parts[1]["text"] == "el [k:rack]"
    assert parts[0]["hide"] == pytest.approx(0.58)
    plan = {"params": {"style": {"captions": {"y": 1500, "font_size": 90, "uppercase": False, "words_per_hit": 2,
                                              "animation": "none"}}},
            "timeline": {"chunks": chunks, "duration": 2.0}}
    doc = parse(build_ass(plan, {"resolution": [1440, 2560], "safe_zone": {}}, {"colors": {}}))
    subs = [e for e in doc["events"] if e["style"] == "Sub"]
    assert all("\\pos(720,1500)" in e["text"] and "\\fs90" in e["text"] for e in subs)
    assert plain(subs[0]["text"]) == "Hoy montamos" and "\\fscx62" not in subs[0]["text"]   # sin pop: animación none


def test_style_notes_for_prompts(monkeypatch):
    import json

    from studio.models import VideoTopic
    from studio.orchestrator.activities import style_notes

    files = {"silver/_references/creador-1/style.json": json.dumps(_style("creador-1", 1.5, 0.85, 2)),
             "silver/_references/creador-1/STYLE.md": "# Estilo de referencia · creador-1\nRápido y directo."}

    class Store:
        def exists(self, path, branch):
            return path in files

        def get_file(self, ref, dest):
            dest.write_text(files[ref.path])
            return dest
    vids = [VideoTopic(id="v1", title="t", topic="t", platforms=["instagram_reels"], style_reference="creador-1"),
            VideoTopic(id="v2", title="t", topic="t", platforms=["tiktok"])]
    creative = style_notes(vids, Store())
    crit = style_notes(vids, Store(), criteria=True)
    assert "Rápido y directo" in creative and "v2" not in creative
    assert "v1 · instagram_reels: subtítulos en mayúsculas, 2 palabras por golpe" in crit and "ajustado" in crit
    assert style_notes([vids[1]], Store()) == ""


def test_style_match_qa_check_lists_deviations_by_name(monkeypatch):
    import json

    from studio.benchmark import measure
    from studio.edge import transcribe_worker
    from studio.orchestrator.activities import style_match

    files = {"silver/_references/creador-1/style.json": json.dumps(_style("creador-1", 1.5, 0.62, 2)),
             "silver/_references/creador-1/meta.json": json.dumps({"name": "Creador Tech"})}

    class Store:
        def exists(self, path, branch):
            return path in files

        def get_file(self, ref, dest):
            dest.write_text(files[ref.path])
            return dest
    monkeypatch.setattr(transcribe_worker, "detect_scenes", lambda p: {"scenes": []})
    monkeypatch.setattr(measure, "measure_video", lambda *a: _style("o", 3.0, 0.62, 2)["measured"])
    c = style_match(Path("/x.mp4"), "creador-1", Store())
    assert c.passed and c.detail == "Se aparta de «Creador Tech» en 1 punto" and "más lento" in c.items[0]
    monkeypatch.setattr(measure, "measure_video", lambda *a: _style("o", 1.5, 0.62, 2)["measured"])
    c = style_match(Path("/x.mp4"), "creador-1", Store())
    assert c.items == [] and "Se parece a «Creador Tech»" in c.detail
    assert style_match(Path("/x.mp4"), "otra", Store()).detail.startswith("la referencia otra no está")


def _it(text, x0, y0, x1, y1):
    return {"text": text, "score": 0.9, "box": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "h": 1280, "w": 720}


def test_text_events_follow_text_by_place_not_by_exact_reading():
    from studio.benchmark.measure import join_lines, text_events

    # el OCR parte una línea en trozos: se unen (misma altura, hueco pequeño); otra línea más abajo no
    joined = join_lines([_it("SABIAS", 420, 900, 560, 940), _it("ESTO NO LO", 160, 902, 400, 942),
                         _it("OTRA", 300, 1000, 400, 1040)])
    assert sorted(j["text"] for j in joined) == ["ESTO NO LO SABIAS", "OTRA"]
    step = 1 / 3
    title = [(i * step, [_it(t, 160, 100, 560, 140)]) for i, t in enumerate(
        ["FASE UNO", "FASE UN0", "FASE UNO", "FASE UNO"])]                  # lectura con ruido: un rótulo
    assert [e["text"] for e in text_events(title, step)] == ["FASE UNO"]
    counter = [(i * step, [_it(str(10 * i + 4), 100 - (5 if i > 9 else 0), 25, 136, 48)]) for i in range(15)]
    evs = text_events(counter, step)                                         # contador que crece de dígitos
    assert len(evs) == 1 and evs[0]["dynamic"] and evs[0]["text"] == "4 … 144"
    subs = [(0.0, [_it("HOY MONTAMOS", 200, 900, 520, 950)]), (step, [_it("HOY MONTAMOS", 200, 900, 520, 950)]),
            (2 * step, [_it("EL RACK", 260, 900, 460, 950)])]               # mismo sitio, otro texto: otro golpe
    assert [e["text"] for e in text_events(subs, step)] == ["HOY MONTAMOS", "EL RACK"]
    noise = [(0.0, [_it("82", 460, 816, 590, 851)])]                         # cifra suelta: ruido
    assert text_events(noise, step) == []
