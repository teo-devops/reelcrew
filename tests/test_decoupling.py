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
    from studio.edge.cloud_gen_worker import higgsfield_generate, runpod_comfy_generate
    from studio.edge.comfy_worker import comfy_generate
    from studio.edge.gfx_worker import render_master_ffmpeg, render_overlay_hyperframes, render_overlay_reelkit
    from studio.edge.resolve_adapter import conform_otio_resolve, render_resolve
    from studio.edge.voice_worker import prepare_reference_ffmpeg, qa_voice_whisper
    from studio.timeline.ffmpeg_conform import conform_otio_ffmpeg
    impl = {f.__name__ for f in (comfy_generate, conform_otio_resolve, render_resolve, conform_otio_ffmpeg,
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
