"""Guardarraíles de arquitectura: la plataforma no se acopla a herramientas concretas."""

import asyncio
import re
import subprocess
from pathlib import Path

import pytest

from studio.agents.registry import load_roles
from studio.config import get_settings
from studio.platforms import capabilities, resolve_capability, routing

TOOL_NAMES = re.compile(r"\b(resolve|davinci|fairlight|fusion|comfy\w*|premiere|after effects|avid)\b", re.I)
ROOT = get_settings().repo_root


def _body(md: Path) -> str:
    _, fm, body = md.read_text(encoding="utf-8").split("---", 2)
    desc = next((line for line in fm.splitlines() if line.startswith("description:")), "")
    return desc + "\n" + body


def test_craft_skills_do_not_name_tools():
    for skill in (ROOT / ".claude" / "skills").iterdir():
        if skill.name.startswith(("tool-", "ops-")):   # tool-*: cómo se hace en cada app; ops-*: operar la plataforma
            continue
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        assert not TOOL_NAMES.search(text), f"skill de oficio '{skill.name}' nombra una herramienta"


def test_role_prompts_do_not_name_tools():
    for role in load_roles().values():
        assert not TOOL_NAMES.search(_body(role.path)), f"rol '{role.name}' nombra una herramienta"


def test_every_capability_provider_resolves():
    for cap, spec in capabilities().items():
        prov, activity, queue = resolve_capability(cap)
        assert prov == spec["default_provider"] and activity and queue


def test_unknown_capability_fails_loudly():
    with pytest.raises(KeyError):
        resolve_capability("gen.hologram")


def test_only_finishing_roles_get_native_nle_mcp():
    for name, r in routing()["roles"].items():
        if "davinci-resolve" in r["mcp"]:
            assert r["queue"] == "resolve-edge", f"{name} tiene MCP nativo pero no corre en la workstation"


def test_capability_activities_are_implemented():
    from studio.edge.benchmark_worker import measure_reference_job
    from studio.edge.cloud_gen_worker import higgsfield_generate, runpod_comfy_generate
    from studio.edge.color_worker import color_check_ffmpeg
    from studio.edge.comfy_worker import comfy_generate
    from studio.edge.frame_worker import extract_frame_ffmpeg
    from studio.edge.gfx_worker import (
        render_master_ffmpeg,
        render_overlay_ass,
        render_overlay_hyperframes,
        render_overlay_reelkit,
    )
    from studio.edge.resolve_adapter import conform_otio_resolve, render_resolve
    from studio.edge.transcribe_worker import transcribe_whisper
    from studio.edge.voice_worker import prepare_reference_ffmpeg, qa_voice_whisper
    from studio.orchestrator.activities import analyze_transcript_job, style_profile_job
    from studio.timeline.ffmpeg_conform import conform_master_ffmpeg, conform_otio_ffmpeg
    impl = {f.__name__ for f in (analyze_transcript_job, style_profile_job, measure_reference_job,
                                 render_overlay_ass, comfy_generate, conform_otio_resolve,
                                 render_resolve, conform_otio_ffmpeg,
                                 conform_master_ffmpeg, extract_frame_ffmpeg, color_check_ffmpeg, transcribe_whisper,
                                 higgsfield_generate, runpod_comfy_generate, render_overlay_reelkit,
                                 render_overlay_hyperframes, render_master_ffmpeg, qa_voice_whisper,
                                 prepare_reference_ffmpeg)}
    for spec in capabilities().values():
        for p in spec["providers"].values():
            assert p["activity"] in impl, f"activity '{p['activity']}' sin adaptador"


def test_workflows_pass_temporal_sandbox():
    from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner
    from temporalio.workflow import _Definition

    from studio.orchestrator.workflows import CampaignWorkflow, CapabilityJobWorkflow, DeliverableWorkflow

    async def check() -> None:
        for wf in (CampaignWorkflow, DeliverableWorkflow, CapabilityJobWorkflow):
            SandboxedWorkflowRunner().prepare_workflow(_Definition.must_from_class(wf))
    asyncio.run(check())


def test_otio_preview_with_ffmpeg(tmp_path: Path):
    from studio.timeline.ffmpeg_conform import conform_local
    from studio.timeline.otio_tools import build, dumps, loads

    def mk(name: str, src: str, audio: bool) -> Path:
        out = tmp_path / name
        cmd = ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", src]
        if audio:
            cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-shortest"]
        subprocess.run([*cmd, "-c:v", "libx264", str(out)], check=True)
        return out

    media = {"silver/p/a/proxy.mp4": mk("a.mp4", "testsrc=size=1920x1080:rate=25:duration=6", True),
             "silver/p/b/proxy.mp4": mk("b.mp4", "testsrc2=size=1280x720:rate=30:duration=5", False)}
    tl = loads(dumps(build("t", 30, [
        {"path": "silver/p/a/proxy.mp4", "in_s": 1, "dur_s": 2, "marker": "hook"},
        {"gap_s": 0.5},
        {"path": "silver/p/b/proxy.mp4", "in_s": 0.5, "dur_s": 1.5}])))
    out = conform_local(tl, lambda p: media[p], tmp_path / "out.mp4", 1080, 1920, 30, tmp_path)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height",
                            "-of", "default=nw=1", str(out)], capture_output=True, text=True).stdout
    assert "width=1080" in probe and "height=1920" in probe
    dur = float(re.search(r"duration=([\d.]+)", probe).group(1))
    assert abs(dur - 4.0) < 0.15


def test_final_conform_uses_originals_and_mixes_audio_tracks(tmp_path: Path):
    """Acabado sin NLE: el conform lee los originales (metadata studio.source) y mezcla la voz en off."""
    import opentimelineio as otio

    from studio.gfx.composite import compose_master, look_filter
    from studio.timeline.ffmpeg_conform import _MEZZ, conform_local, mix_audio_tracks
    from studio.timeline.otio_tools import build

    def mk(name: str, args: list[str]) -> Path:
        out = tmp_path / name
        subprocess.run(["ffmpeg", "-loglevel", "error", *args, str(out)], check=True)
        return out

    orig = mk("orig.mp4", ["-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30:duration=4", "-f", "lavfi",
                           "-i", "sine=frequency=300:duration=4", "-shortest", "-c:v", "libx264"])
    voice = mk("voice.wav", ["-f", "lavfi", "-i", "sine=frequency=900:duration=2"])
    media = {"silver/p/a/proxy.mp4": tmp_path / "nope.mp4", "bronze/p/a.mp4": orig, "silver/p/vo/b01.wav": voice}
    tl = build("t", 30, [{"path": "silver/p/a/proxy.mp4", "source": "bronze/p/a.mp4", "in_s": 0, "dur_s": 3}])
    a1 = otio.schema.Track(name="VO", kind=otio.schema.TrackKind.Audio, metadata={"studio": {"gain_db": -3}})
    a1.append(otio.schema.Gap(source_range=otio.opentime.TimeRange(duration=otio.opentime.from_seconds(1, 30))))
    vo_ref = otio.schema.ExternalReference(target_url="silver/p/vo/b01.wav")
    a1.append(otio.schema.Clip(name="vo", media_reference=vo_ref,
                               source_range=otio.opentime.TimeRange(otio.opentime.from_seconds(0, 30),
                                                                    otio.opentime.from_seconds(2, 30))))
    tl.tracks.append(a1)
    video = conform_local(tl, lambda p: media[p], tmp_path / "v.mp4", 1080, 1920, 30, tmp_path,
                          prefer_source=True, enc=_MEZZ)                      # el proxy no existe: usa el original
    mixed = mix_audio_tracks(tl, lambda p: media[p], video, tmp_path / "conform.mp4")
    assert mixed.name == "conform.mp4"
    spec = {"resolution": [1080, 1920], "fps": [30], "loudness_lufs": -14, "true_peak_dbtp": -1}
    assert look_filter({"eq": {"contrast": 9, "saturation": 1.2}}) == "eq=contrast=2:saturation=1.2"  # acotado
    m = compose_master(mixed, [], spec, tmp_path / "master.mp4", look={"eq": {"contrast": 1.1}})
    assert abs(m["duration_s"] - 3) < 0.15 and (m["width"], m["height"]) == (1080, 1920)
    assert abs(m["loudness_lufs"] + 14) <= 1.0 and m["true_peak_dbtp"] <= -1.0


def test_comfyui_templates_point_at_real_nodes():
    """Cada parámetro de cada plantilla ComfyUI apunta a un nodo e input que existen en su grafo."""
    import json

    import yaml

    from studio.integrations.templates import list_templates, workflows_dir
    for d in sorted((workflows_dir() / "comfyui").iterdir()):
        if not (d / "manifest.yaml").exists():
            continue
        m = yaml.safe_load((d / "manifest.yaml").read_text("utf-8"))
        g = json.loads((d / "workflow.json").read_text("utf-8"))
        for name, spec in m.get("params", {}).items():
            node, field = spec["target"].split(".", 1)
            assert node in g and field in g[node]["inputs"], f"{d.name}.{name} -> {spec['target']} no existe"
    t = list_templates()
    assert t["ltx_i2v"]["family"] == t["ltx_t2v"]["family"] == "video"
    assert t["ltx_i2v"]["params"]["input_image"]["type"] == "input"


def test_extract_frames_from_material(tmp_path: Path):
    from studio.edge.frame_worker import extract_frames
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=3",
                    "-c:v", "libx264", str(video)], check=True)
    files = extract_frames(video, [0.5, 2.0], tmp_path / "f")
    assert len(files) == 2 and all(f.stat().st_size > 1000 for f in files)
    with pytest.raises(ValueError, match="final"):
        extract_frames(video, [9.0], tmp_path / "g")


def test_every_template_weight_is_in_the_models_inventory():
    """Cada checkpoint / codificador que nombra una plantilla ComfyUI lo descarga scripts/models.py."""
    import json

    import yaml

    from studio.integrations.templates import workflows_dir
    inv = yaml.safe_load((workflows_dir().parent / "config" / "models.yaml").read_text("utf-8"))["models"]
    files = {m["file"] for fam in inv.values() for m in fam or []}
    for d in (workflows_dir() / "comfyui").iterdir():
        if not (d / "workflow.json").exists():
            continue
        for node in json.loads((d / "workflow.json").read_text("utf-8")).values():
            for k in ("ckpt_name", "clip_name"):
                if k in node["inputs"]:
                    assert node["inputs"][k] in files, f"{d.name}: {node['inputs'][k]} no está en config/models.yaml"


def test_every_generation_template_has_a_distinct_label():
    """Cada plantilla tiene un nombre legible propio: en la web no se distinguen por el id (ltx_i2v / ltx_t2v)."""
    from studio.integrations.templates import list_templates
    t = list_templates()
    assert t["ltx_i2v"]["label"] == "Imagen → vídeo" and t["ltx_t2v"]["label"] == "Texto → vídeo"
    labels = [v["label"] for v in t.values()]
    assert all(lab != name for name, lab in zip(t, labels, strict=True)), "plantilla sin label en su manifest.yaml"
    assert len(set(labels)) == len(labels), "dos plantillas con la misma etiqueta"


def test_contact_sheet_fits_what_the_agent_can_read(tmp_path: Path):
    """Un vertical 1080x1920 daba una hoja de 1920x3408 que desbordaba el mensaje del agente."""
    from studio.medallion.media import contact_sheet
    src = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=25:duration=80",
                    "-c:v", "libx264", "-preset", "ultrafast", str(src)], check=True)
    out = contact_sheet(src, tmp_path / "contact.jpg")
    w, h = (int(x) for x in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of",
                                             "csv=p=0", str(out)], capture_output=True, text=True).stdout.split(","))
    assert max(w, h) <= 1568 and out.stat().st_size < 400_000


def test_agents_accept_large_messages():
    from studio.agents.registry import get_role
    from studio.agents.runtime import build_options
    assert build_options(get_role("creative-director"), None).max_buffer_size >= 16 * 1024 * 1024


def test_otio_loads_tolerates_misspelled_schema_key():
    """Los agentes escriben a veces OTIO_SchemaVersion en vez de OTIO_SCHEMA: se acepta igual."""
    import json

    import pytest

    from studio.timeline.otio_tools import build, dumps, loads

    good = dumps(build("t", 24, [{"path": "silver/p/a/proxy.mp4", "in_s": 1, "dur_s": 2, "marker": "hook"}]))
    bad = good.replace('"OTIO_SCHEMA"', '"OTIO_SchemaVersion"')
    tl = loads(bad)
    assert abs(tl.duration().to_seconds() - 2.0) < 1e-6
    assert [m.name for c in tl.find_clips() for m in c.markers] == ["hook"]
    with pytest.raises(ValueError, match="Timeline.1"):
        loads(json.dumps({"name": "sin esquema"}))


def test_color_measure_detects_desaturation_and_keeps_skin(tmp_path: Path):
    """media.color: bajar saturación se mide en global y en la zona magenta; el tono de piel no se mueve."""
    import pytest

    np = pytest.importorskip("numpy")
    Image = pytest.importorskip("PIL.Image")

    from studio.edge.color_worker import _frame, _rgb, compare, masks, measure
    from studio.gfx.composite import look_filter

    img = np.zeros((200, 200, 3), np.uint8)
    img[:, :100] = (210, 40, 160)      # pared magenta
    img[:, 100:] = (224, 172, 140)     # piel
    Image.fromarray(img).save(tmp_path / "src.png")
    subprocess.run(["ffmpeg", "-v", "error", "-loop", "1", "-i", str(tmp_path / "src.png"), "-t", "1",
                    "-pix_fmt", "yuv444p", "-c:v", "libx264", "-qp", "0", str(tmp_path / "v.mp4")], check=True)
    before = _rgb(_frame(tmp_path / "v.mp4", 0.5, tmp_path / "b.png"))
    m = masks(before)
    assert m["magenta"].mean() > 0.3 and m["skin"].mean() > 0.3
    after = _rgb(_frame(tmp_path / "v.mp4", 0.5, tmp_path / "a.png", look_filter({"eq": {"saturation": 0.8}})))
    s = compare([{"shot": "v@0.5s", "before": measure(before, m), "after": measure(after, m)},
                 {"shot": "v@0.6s", "before": measure(before, m), "after": measure(after, m)}])
    shot = s["per_shot"][0]
    assert shot["sat_change_pct"] < -10 and shot["magenta_sat_change_pct"] < -10
    assert shot["skin_hue_shift_deg"] <= 5
    assert shot["skin_line_offset_deg"] is not None and shot["skin_line_offset_deg"] < 20   # piel cerca de 123°
    assert s["continuity"][0]["delta_e"] == 0 and s["continuity"][0]["exposure_stops"] == 0


def test_look_filter_applies_selective_before_balance():
    """Balance antes del selectivo empujaba la gorra burdeos al magenta y salían manchas grises."""
    from studio.gfx.composite import look_filter

    f = look_filter({"balance": {"bm": 0.08}, "selective": [{"colors": "m", "saturation": -1}],
                     "eq": {"contrast": 0.9}})
    assert f.index("huesaturation") < f.index("colorbalance") < f.index("eq=")


def test_conform_dialogue_bus_replaces_camera_audio_and_keeps_timeline_fps(tmp_path: Path):
    """Pista bus DIA = diálogo ya procesado: sustituye al audio de cámara (si se sumaran, la voz saldría
    duplicada y +6 dB). Y el conform respeta el ritmo del timeline (24) si la plataforma lo admite."""
    import json as _json

    import opentimelineio as otio

    from studio.timeline.ffmpeg_conform import conform_local, mix_audio_tracks, timeline_fps
    from studio.timeline.otio_tools import build

    def mk(name: str, args: list[str]) -> Path:
        out = tmp_path / name
        subprocess.run(["ffmpeg", "-loglevel", "error", *args, str(out)], check=True)
        return out

    cam = mk("cam.mp4", ["-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=3", "-f", "lavfi",
                         "-i", "sine=frequency=300:duration=3", "-shortest", "-c:v", "libx264"])
    dia = mk("dia.wav", ["-f", "lavfi", "-i", "sine=frequency=300:duration=2"])

    def lufs(p: Path) -> float:
        err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af",
                              "loudnorm=print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
        return float(_json.loads(err[err.rindex("{"):err.rindex("}") + 1])["input_i"])

    tl = build("t", 24, [{"path": "silver/p/a/proxy.mp4", "in_s": 0.5, "dur_s": 2}])
    assert timeline_fps(tl, [24, 25, 30]) == 24 and timeline_fps(tl, [25, 30]) == 25
    media = {"silver/p/a/proxy.mp4": cam, "silver/p/v/dia.wav": dia}
    video = conform_local(tl, lambda p: media[p], tmp_path / "v.mp4", 360, 640, 24, tmp_path)
    fr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                         "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout.strip()
    assert fr == "24/1"

    track = otio.schema.Track(name="A1 DIA", kind=otio.schema.TrackKind.Audio, metadata={"studio": {"bus": "DIA"}})
    track.append(otio.schema.Clip(name="dia", media_reference=otio.schema.ExternalReference(
        target_url="silver/p/v/dia.wav"), source_range=otio.opentime.TimeRange(
        otio.opentime.from_seconds(0, 24), otio.opentime.from_seconds(2, 24))))
    tl.tracks.append(track)
    out = mix_audio_tracks(tl, lambda p: media[p], video, tmp_path / "mix.mp4")
    assert abs(lufs(out) - lufs(dia)) < 1.0          # suena como el diálogo, no diálogo + cámara (+6 dB)
