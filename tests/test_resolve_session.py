"""Sesión interactiva en Resolve (ADR-0010): marcas del brief, traslado del look, códecs validados, decisión
`skip`, la CLI de la estación y el render de la sesión contra un Resolve falso. El flujo del workflow está en
tests/test_orchestration.py (activities falsas)."""

import asyncio
from pathlib import Path

import pytest

from studio.edge.resolve_adapter import look_to_cdl, pick_codec, project_name, session_size
from studio.edge.resolve_session import find_gate, session_prompt
from studio.models import (
    AssetRef,
    CreativePlan,
    DeliverableSpec,
    ResolveSession,
    ResolveSessionInput,
    TaskGraph,
    TaskSpec,
    VideoTopic,
    VideoTreatments,
)
from studio.orchestrator.treatments import apply_treatments, normalize_graph
from studio.platforms import platform_spec


def _plan(edit: str = "new_edit") -> tuple[CreativePlan, list[VideoTopic]]:
    v = VideoTopic(id="v1", title="t", topic="t", treatments=VideoTreatments(edit=edit, resolve_session=True),
                   source_assets=[AssetRef(layer="bronze", path="bronze/p/2026-11-30/cam/a.mp4")])
    d = DeliverableSpec(id="d1", video_id="v1", name="Reel", platform="instagram_reels", duration_s=30, aspect="9:16")
    return CreativePlan(brief_id="b", concept="c", key_message="m", look_and_feel="l", sound_direction="s",
                        deliverables=[d]), [v]


def test_session_only_with_a_station_and_a_new_edit():
    plan, videos = _plan()
    assert apply_treatments(plan, videos, resolve_session_enabled=True).deliverables[0].resolve_session
    plan, videos = _plan()
    out = apply_treatments(plan, videos, resolve_session_enabled=False)
    assert not out.deliverables[0].resolve_session and "estación de Resolve" in out.risks[0]
    plan, videos = _plan("keep_edit")
    out = apply_treatments(plan, videos, resolve_session_enabled=True)
    assert not out.deliverables[0].resolve_session and "montaje subido" in out.risks[0]
    assert "resolve_session" in VideoTreatments(resolve_session=True).requested()


def test_with_a_session_the_ffmpeg_master_has_no_gate_of_its_own():
    d = DeliverableSpec(id="d1", name="R", platform="tiktok", duration_s=10, aspect="9:16", resolve_session=True)
    g = TaskGraph(deliverable_id="d1", tasks=[TaskSpec(id="render-master", role="finishing-editor", objective="m",
                                                       human_gate=True),
                                              TaskSpec(id="copy", role="social-strategist", objective="c",
                                                       human_gate=True)])
    normalize_graph(g, d)
    assert [t.human_gate for t in g.tasks] == [False, True]


def test_look_becomes_an_approximate_cdl_and_selective_is_noted():
    cdl, notes = look_to_cdl({"eq": {"contrast": 1.2, "brightness": 0.02, "gamma": 1.25, "saturation": 0.9},
                              "balance": {"rh": 0.1, "bs": -0.2}, "selective": [{"colors": "m", "saturation": -0.5}]})
    slope = [float(x) for x in cdl["Slope"].split()]
    offset = [float(x) for x in cdl["Offset"].split()]
    assert slope == pytest.approx([1.2 * 1.05, 1.2, 1.2]) and cdl["Saturation"] == 0.9
    assert offset[0] == pytest.approx(0.5 * (1 - 1.2) + 0.02) and offset[2] == pytest.approx(offset[1] - 0.02)
    assert [float(x) for x in cdl["Power"].split()] == pytest.approx([0.8] * 3)
    assert cdl["NodeIndex"] == 1 and "cualificador" in notes[0]
    assert look_to_cdl(None) == (None, [])


def test_intermediate_codec_is_picked_from_what_the_install_offers():
    codecs = {"H.264": "H264", "Apple ProRes 422 HQ": "ProRes422HQ", "DNxHR HQX 10-bit": "dnxhr_hqx"}
    assert pick_codec(codecs) == "dnxhr_hqx"
    assert pick_codec({"Apple ProRes 422 HQ": "ProRes422HQ"}) == "ProRes422HQ"
    with pytest.raises(RuntimeError, match="Ninguno"):
        pick_codec({"H.264": "H264"})


def test_session_timeline_size_and_project_per_deliverable():
    ig = platform_spec("instagram_reels")
    assert session_size(ig, [3840, 2160]) == (2160, 3840) and session_size(ig, [2160, 1080]) == (1440, 2560)
    assert session_size(platform_spec("youtube"), [3840]) == (3840, 2160)
    assert project_name("cmp-1", "ig") == "cmp-1__ig"


GATE = {"id": "cmp-1--v1--ig:resolve-session:1", "kind": "resolve-session", "status": "pending", "campaign_id": "cmp-1",
        "video_id": "v1", "deliverable_id": "ig",
        "payload": {"project": "cmp-1__ig", "timeline": "ig_sesion_r1", "size": [1440, 2560], "fps": 30,
                    "expires_at": "2026-12-02T10:00:00+00:00", "notes": ["selective"], "problems": ["true peak 0.4"],
                    "master_ffmpeg": "silver/cmp-1/v1/ig/master_v1.mp4",
                    "command": "make resolve-session CAMPAIGN=cmp-1 DELIVERABLE=ig"}}


def test_cli_finds_the_pending_session_and_builds_the_context(capsys, monkeypatch):
    from studio.edge import resolve_session as rs

    old = {**GATE, "id": "cmp-1--v1--ig:resolve-session:0", "status": "rejected"}
    assert find_gate([old, GATE, {**GATE, "deliverable_id": "tk"}], "ig") is GATE
    assert find_gate([old], "ig") is None
    p = session_prompt(GATE)
    assert "cmp-1__ig" in p and "silver/cmp-1/v1/ig/finishing-session/" in p and "NO cumplió: true peak 0.4" in p

    async def gates(_):
        return [GATE]
    monkeypatch.setattr(rs, "_gates", gates)
    rs.main(["--campaign", "cmp-1", "--deliverable", "ig", "--dry-run"])
    out = capsys.readouterr().out
    assert '"interactive-finisher"' in out and ".mcp.resolve.json" in out and "--strict-mcp-config" in out
    with pytest.raises(SystemExit, match="No hay sesión"):
        rs.main(["--campaign", "cmp-1", "--deliverable", "otro", "--dry-run"])


def test_skip_is_the_only_action_of_a_session_gate_and_needs_no_notes():
    from studio.orchestrator.client import GateError, Studio

    sent = []

    class S(Studio):
        def __init__(self):
            pass

        async def gate(self, gate_id):
            return {**GATE, "review_in": "web"}

        async def approve(self, gate_id, approved, notes="", by="human", action=""):
            sent.append((approved, action))

    asyncio.run(S().decide(GATE["id"], True, "", "ana", "skip"))
    assert sent == [(False, "skip")]                                   # skip nunca aprueba
    with pytest.raises(GateError, match="solo vale 'skip'"):
        asyncio.run(S().decide(GATE["id"], False, "", "ana", "abort"))


class _FakeProject:
    def __init__(self, tmp: Path):
        self.settings, self.rendering = {}, [True, False]

    def GetName(self):  # noqa: N802
        return "cmp-1__ig"

    def GetTimelineCount(self):  # noqa: N802
        return 1

    def GetTimelineByIndex(self, i):  # noqa: N802
        return type("T", (), {"GetName": lambda s: "ig_sesion_r1"})()

    def IsRenderingInProgress(self):  # noqa: N802
        return self.rendering.pop(0) if self.rendering else False

    def SetCurrentTimeline(self, tl):  # noqa: N802
        return True

    def GetRenderCodecs(self, ext):  # noqa: N802
        return {"DNxHR HQX 10-bit": "dnxhr_hqx"}

    def SetCurrentRenderFormatAndCodec(self, fmt, codec):  # noqa: N802
        self.format = (fmt, codec)
        return True

    def SetRenderSettings(self, s):  # noqa: N802
        self.settings = s
        return True

    def AddRenderJob(self):  # noqa: N802
        return "job1"

    def StartRendering(self, jobs, isInteractiveMode=False):  # noqa: N802, N803
        Path(self.settings["TargetDir"], self.settings["CustomName"] + ".mov").write_bytes(b"mov")

    def GetRenderJobStatus(self, j):  # noqa: N802
        return {"JobStatus": "Complete"}

    def DeleteRenderJob(self, j):  # noqa: N802
        return True


def test_render_session_waits_for_a_manual_render_and_uploads_the_intermediate(tmp_path, monkeypatch):
    from temporalio.testing import ActivityEnvironment

    from studio.edge import resolve_adapter as ra

    proj = _FakeProject(tmp_path)
    pm = type("PM", (), {"LoadProject": lambda s, n: proj, "GetCurrentProject": lambda s: proj,
                         "SaveProject": lambda s: True})()
    monkeypatch.setattr(ra, "_resolve", lambda: type("R", (), {"GetProjectManager": lambda s: pm})())
    monkeypatch.setattr(ra.time, "sleep", lambda s: None)
    saved = []

    class Store:
        def put_file(self, local, path, branch, kind="video", meta=None):
            saved.append((path, Path(local).read_bytes(), meta))
            return AssetRef(layer="silver", path=path, branch=branch)

        def commit(self, *a, **k):
            return "c"
    monkeypatch.setattr(ra, "MediaStore", Store)
    d = DeliverableSpec(id="ig", video_id="v1", name="R", platform="instagram_reels", duration_s=30, aspect="9:16")
    s = ResolveSession(project="cmp-1__ig", timeline="ig_sesion_r1", width=1440, height=2560, fps=30,
                       master_path="silver/cmp-1/v1/ig/master_v1.mp4")
    res = ActivityEnvironment().run(ra.render_resolve_session, ResolveSessionInput(
        campaign_id="cmp-1", branch="campaign-cmp-1", deliverable=d, results=[], revision=2, session=s))
    assert proj.format == ("mov", "dnxhr_hqx") and proj.settings["AudioBitDepth"] == 24
    assert saved[0][0] == "silver/cmp-1/v1/ig/finishing-session/session_r2.mov" and saved[0][1] == b"mov"
    assert res.outputs[0].path.endswith("session_r2.mov") and proj.rendering == []   # esperó al render manual
