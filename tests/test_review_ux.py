"""Vídeos/temáticas, enrutado de gates, telemetría, feed de actividad -> AG-UI y decisiones de Kitsu."""

import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock, ToolResultBlock, ToolUseBlock, UserMessage

from studio import telemetry
from studio.activity_feed import FeedContext, events_from_message
from studio.agui import to_agui
from studio.config import get_settings
from studio.integrations.kitsu import decision_from_status, pick_preview
from studio.models import AssetRef, Brief, CreativePlan, DeliverableSpec, GateInfo, GateKind, VideoTopic
from studio.orchestrator.activities import assign_videos, check_production
from studio.platforms import review_target, routing


# ------------------------------------------------------------------ vídeos y temáticas
def test_brief_without_videos_is_one_video():
    b = Brief(title="T", objective="Generar deseo", platforms=["tiktok"],
              source_assets=[AssetRef(layer="bronze", path="bronze/a.mov")])
    [v] = b.effective_videos()
    assert v.topic == "Generar deseo" and v.platforms == ["tiktok"] and v.source_assets[0].path == "bronze/a.mov"
    assert v.id == b.effective_videos()[0].id          # estable: el workflow lo recalcula igual


def test_videos_inherit_brief_platforms_and_dedupe_assets():
    a = AssetRef(layer="bronze", path="bronze/a.mov")
    b = Brief(title="T", objective="o", platforms=["tiktok", "instagram_reels"], source_assets=[a], videos=[
        VideoTopic(id="v1", title="Ep1", topic="x", source_assets=[a]),
        VideoTopic(id="v2", title="Ep2", topic="y", platforms=["youtube_shorts"],
                   source_assets=[AssetRef(layer="bronze", path="bronze/b.mov")])])
    v1, v2 = b.effective_videos()
    assert v1.platforms == ["tiktok", "instagram_reels"] and v2.platforms == ["youtube_shorts"]
    assert [x.path for x in b.all_source_assets()] == ["bronze/a.mov", "bronze/b.mov"]


def test_brief_rejects_unsafe_or_repeated_ids():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Brief(id="brf:1", title="t", objective="o")
    with pytest.raises(ValidationError):
        Brief(title="t", objective="o", videos=[VideoTopic(id="v1", title="a", topic="x"),
                                                VideoTopic(id="v1", title="b", topic="y")])


def _plan(*video_ids: str) -> CreativePlan:
    return CreativePlan(brief_id="b", concept="c", key_message="m", look_and_feel="l", sound_direction="s",
                        deliverables=[DeliverableSpec(id=f"d{i}", video_id=v, name="n", platform="tiktok",
                                                      duration_s=10, aspect="9:16") for i, v in enumerate(video_ids)])


def test_assign_videos_single_video_fills_missing():
    p = assign_videos(_plan("", ""), [VideoTopic(id="v1", title="t", topic="x")])
    assert {d.video_id for d in p.deliverables} == {"v1"}


def test_assign_videos_rejects_unknown_and_uncovered_videos():
    vids = [VideoTopic(id="v1", title="a", topic="x"), VideoTopic(id="v2", title="b", topic="y")]
    with pytest.raises(ValueError, match="desconocido"):
        assign_videos(_plan("v1", "v9"), vids)
    with pytest.raises(ValueError, match="sin entregables"):
        assign_videos(_plan("v1", "v1"), vids)


def test_assign_videos_rejects_duplicate_or_unsafe_deliverable_ids():
    vids = [VideoTopic(id="v1", title="a", topic="x")]
    p = _plan("v1", "v1")
    p.deliverables[1].id = p.deliverables[0].id
    with pytest.raises(ValueError, match="repetido"):
        assign_videos(p, vids)
    p = _plan("v1")
    p.deliverables[0].id = "tik:tok"
    with pytest.raises(ValueError, match="no válido"):
        assign_videos(p, vids)


def test_check_production_needs_one_graph_per_deliverable():
    from studio.models import ProductionPlan, Role, TaskGraph, TaskSpec
    plan = _plan("v1", "v1")
    def g(d: str, tid: str = "edit") -> TaskGraph:
        return TaskGraph(deliverable_id=d, tasks=[TaskSpec(id=tid, role=Role.STORY_EDITOR, objective="o")])
    check_production(plan, ProductionPlan(brief_id="b", graphs=[g("d0"), g("d1")]))
    with pytest.raises(ValueError, match="un TaskGraph por entregable"):
        check_production(plan, ProductionPlan(brief_id="b", graphs=[g("d0")]))
    with pytest.raises(ValueError, match="no válidos"):
        check_production(plan, ProductionPlan(brief_id="b", graphs=[g("d0"), g("d1", "a/b")]))


def test_feed_encode_keeps_ids_and_ts_when_clipping():
    import json

    from studio.activity_feed import encode
    ev = json.loads(encode({"run_id": "r1", "ts": 1.5, "type": "text", "text": "x" * 20000}))
    assert ev["run_id"] == "r1" and ev["ts"] == 1.5 and len(ev["text"]) <= 300


def test_review_target_uses_pinned_config():
    pinned = {"default": "web", "roles": {"colorist": "web"}}
    assert review_target("task", "colorist", pinned) == "web"     # aunque review.yaml diga kitsu
    assert review_target("task", "story-editor", {}) == "web"     # sin config fijada: web


# ------------------------------------------------------------------ dónde se revisa cada gate
def test_media_gates_go_to_kitsu_text_gates_to_web():
    assert review_target("task", "story-editor") == "kitsu"      # picture lock
    assert review_target("task", "colorist") == "kitsu"          # look
    assert review_target("task", "finishing-editor") == "kitsu"  # versión final
    assert review_target("task", "social-strategist") == "web"
    assert review_target("creative-plan") == "web" and review_target("final-review") == "web"


def test_every_role_has_a_review_destination():
    for role in routing()["roles"]:
        assert review_target("task", role) in {"web", "kitsu"}


def test_gate_series_groups_revisions():
    g = GateInfo(id="cmp-1--v1--d1:edit:2", kind=GateKind.TASK, title="t", campaign_id="cmp-1")
    assert g.series == "cmp-1--v1--d1:edit"


# ------------------------------------------------------------------ telemetría
def test_agent_env_is_empty_without_endpoint(monkeypatch):
    monkeypatch.setattr(get_settings(), "otel_endpoint", "")
    assert telemetry.agent_env({"studio.role": "colorist"}) == {}
    assert telemetry.interceptors() == [] and telemetry.trace_url("abc") == ""


def test_agent_env_exports_traces_to_langfuse(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "otel_endpoint", "http://langfuse:3000/api/public/otel/")
    monkeypatch.setattr(s, "langfuse_public_key", "pk")
    monkeypatch.setattr(s, "langfuse_secret_key", "sk")
    env = telemetry.agent_env({"studio.role": "colorist", "studio.campaign_id": "cmp 1"})
    assert env["CLAUDE_CODE_ENABLE_TELEMETRY"] == "1" and env["CLAUDE_CODE_ENHANCED_TELEMETRY_BETA"] == "1"
    assert env["OTEL_TRACES_EXPORTER"] == "otlp" and env["OTEL_METRICS_EXPORTER"] == "none"
    assert env["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://langfuse:3000/api/public/otel"
    assert env["OTEL_EXPORTER_OTLP_HEADERS"].startswith("Authorization=Basic%20")
    assert "studio.campaign_id=cmp%201" in env["OTEL_RESOURCE_ATTRIBUTES"]
    assert "OTEL_LOG_USER_PROMPTS" not in env      # contenido solo si se aprueba explícitamente
    assert telemetry.trace_url("abc").endswith("/project/studio/traces/abc")


def test_build_options_passes_telemetry_env(monkeypatch):
    from studio.agents.registry import get_role
    from studio.agents.runtime import build_options
    monkeypatch.setattr(get_settings(), "otel_endpoint", "http://collector:4318")
    opts = build_options(get_role("colorist"), None, {"studio.task_id": "color"})
    assert opts.env["OTEL_TRACES_EXPORTER"] == "otlp"
    assert "studio.role=colorist" in opts.env["OTEL_RESOURCE_ATTRIBUTES"]


# ------------------------------------------------------------------ feed de actividad -> AG-UI
CTX = FeedContext(campaign_id="cmp-1", role="colorist", task_id="color", deliverable_id="d1", video_id="v1",
                  run_id="r1")


def _result(is_error: bool) -> ResultMessage:
    return ResultMessage(subtype="error" if is_error else "success", duration_ms=1, duration_api_ms=1,
                         is_error=is_error, num_turns=1, session_id="s", total_cost_usd=0.25,
                         result="boom" if is_error else "ok")


def test_feed_translates_sdk_messages():
    a = AssistantMessage(content=[TextBlock(text="Aplico el look"),
                                  ToolUseBlock(id="t1", name="mcp__capabilities__submit_job",
                                               input={"capability": "timeline.conform"})], model="m")
    u = UserMessage(content=[ToolResultBlock(tool_use_id="t1", content="job-123", is_error=False)])
    evs = events_from_message(CTX, a) + events_from_message(CTX, u) + events_from_message(CTX, _result(False))
    assert [e["type"] for e in evs] == ["text", "tool_call", "tool_result", "run_finished"]
    assert all(e["campaign_id"] == "cmp-1" and e["task_id"] == "color" for e in evs)
    assert evs[-1]["cost_usd"] == 0.25
    assert events_from_message(CTX, _result(True))[0]["type"] == "run_error"


def test_feed_clips_long_text():
    a = AssistantMessage(content=[TextBlock(text="x" * 5000)], model="m")
    assert len(events_from_message(CTX, a)[0]["text"]) <= 1500


def test_agui_events_carry_role_and_task():
    base = {"campaign_id": "cmp-1", "role": "colorist", "task_id": "color", "deliverable_id": "d1",
            "video_id": "v1", "run_id": "r1"}
    started, office = to_agui({**base, "type": "run_started"})
    # Cada ejecución de un rol es un subagente del hilo de la campaña (ADR-0007)
    assert started.type == "SUBAGENT_STARTED" and started.subagent_run_id == "r1" and started.name == "colorist"
    assert office.type == "ACTIVITY_SNAPSHOT" and office.content["state"] == "working"
    call = to_agui({**base, "type": "tool_call", "tool_call_id": "t1", "name": "x", "args": "{}"})
    assert [e.type for e in call] == ["TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_END", "ACTIVITY_SNAPSHOT"]
    assert call[0].metadata["role"] == "colorist" and call[0].metadata["video_id"] == "v1"
    assert call[0].subagent_run_id == "r1"
    assert to_agui({**base, "type": "run_error", "message": "x"})[0].type == "SUBAGENT_ERROR"
    assert to_agui({**base, "type": "desconocido"}) == []


# ------------------------------------------------------------------ Kitsu
def test_kitsu_status_to_decision():
    assert decision_from_status("wfa") is None and decision_from_status("wip") is None
    assert decision_from_status("Done", "", "Ana")["approved"] is True
    d = decision_from_status("retake", "Corta el hook a 2 s", "Ana")
    assert d == {"approved": False, "notes": "[Kitsu] Corta el hook a 2 s", "by": "Ana"}
    assert "anotaciones" in decision_from_status("retake")["notes"]   # retake sin comentario sigue dando contexto


def test_kitsu_preview_is_last_video_output():
    g = GateInfo(id="x:edit:0", kind=GateKind.TASK, title="t", campaign_id="c", payload={"outputs": [
        {"layer": "silver", "path": "silver/p/a.otio", "kind": "timeline"},
        {"layer": "silver", "path": "silver/p/preview_v1.mp4", "kind": "video"},
        {"layer": "silver", "path": "silver/p/preview_v2.mp4", "kind": "video"}]})
    assert pick_preview(g).path == "silver/p/preview_v2.mp4"
    assert pick_preview(GateInfo(id="x:a:0", kind=GateKind.TASK, title="t", campaign_id="c")) is None


def test_kitsu_activity_is_noop_without_kitsu(monkeypatch):
    from studio.integrations.kitsu import publish_gate_to_kitsu
    monkeypatch.setattr(get_settings(), "kitsu_url", "")
    ref = publish_gate_to_kitsu(GateInfo(id="x:a:0", kind=GateKind.TASK, title="t", campaign_id="c"))
    assert ref.url == "" and ref.task_id == ""


@pytest.mark.asyncio
async def test_bridge_reconcile_only_decides_kitsu_gates(monkeypatch):
    from studio.edge import kitsu_bridge

    gates = [GateInfo(id="c--v--d:edit:0", kind=GateKind.TASK, title="t", campaign_id="c", review_in="kitsu",
                      kitsu_task_id="k1"),
             GateInfo(id="c--v--d:color:0", kind=GateKind.TASK, title="t", campaign_id="c", review_in="kitsu",
                      kitsu_task_id="k2"),
             GateInfo(id="c:creative-plan:r0", kind=GateKind.CREATIVE_PLAN, title="t", campaign_id="c")]
    sent: list[tuple] = []

    class FakeStudio:
        async def list_campaigns(self, running_only=False, limit=50):
            return [{"campaign_id": "c"}]

        async def gates(self, cid):
            return gates

        async def approve(self, *a):
            sent.append(a)

    states = {"k1": ("retake", "más corto", "Ana"), "k2": ("wfa", "", "")}
    monkeypatch.setattr(kitsu_bridge, "_read_task", lambda tid: states[tid])
    assert await kitsu_bridge.reconcile(FakeStudio()) == 1
    assert sent == [("c--v--d:edit:0", False, "[Kitsu] más corto", "Ana")]


# ---------------------------------------------------------------- tratamientos por vídeo (ADR-0009)
def _vid(**treatments) -> VideoTopic:
    return VideoTopic(id="v1", title="a", topic="x", treatments=treatments,
                      source_assets=[AssetRef(layer="bronze", path="bronze/p/2026-11-25/movil/a.mp4", kind="video")])


def test_apply_treatments_forces_what_was_asked():
    from studio.orchestrator.treatments import apply_treatments
    p = apply_treatments(_plan("v1"), [_vid(edit="new_edit", captions=True, voiceover=True, grade_mix=True,
                                            images=True, intensity="full")])
    d = p.deliverables[0]
    assert (d.edit_mode, d.needs_captions, d.needs_voiceover, d.needs_grade_mix, d.needs_thumbnail, d.intensity) == \
        ("full_edit", True, True, True, True, "full")
    assert d.needs_genai is False                     # no marcado: lo decide la IA (aquí no lo puso)


def test_keep_edit_uses_the_uploaded_video_as_base_and_skips_grade():
    from studio.orchestrator.treatments import apply_treatments
    d = apply_treatments(_plan("v1"), [_vid(edit="keep_edit", motion=True, grade_mix=True)]).deliverables[0]
    assert d.edit_mode == "overlay_on_base" and d.base_asset.endswith("a.mp4")
    assert d.needs_motion and not d.needs_grade_mix   # la base no se toca


def test_keep_edit_without_video_material_is_rejected():
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match="Mantener mi montaje"):
        VideoTopic(title="a", topic="x", treatments={"edit": "keep_edit"})


def test_production_must_honour_treatments():
    from studio.models import ProductionPlan, Role, TaskGraph, TaskSpec
    from studio.orchestrator.treatments import apply_treatments
    plan = apply_treatments(_plan("v1"), [_vid(voiceover=True)])
    only_edit = TaskGraph(deliverable_id="d0", tasks=[TaskSpec(id="edit", role=Role.STORY_EDITOR, objective="o")])
    with pytest.raises(ValueError, match="voz en off"):
        check_production(plan, ProductionPlan(brief_id="b", graphs=[only_edit]))
    ok = TaskGraph(deliverable_id="d0", tasks=[TaskSpec(id="vo", role=Role.VOICE_ARTIST, objective="o"),
                                                TaskSpec(id="edit", role=Role.STORY_EDITOR, objective="o",
                                                         depends_on=["vo"])])
    check_production(plan, ProductionPlan(brief_id="b", graphs=[ok]))
    keep = apply_treatments(_plan("v1"), [_vid(edit="keep_edit")])
    with pytest.raises(ValueError, match="overlay_on_base"):
        check_production(keep, ProductionPlan(brief_id="b", graphs=[only_edit]))
