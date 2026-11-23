from datetime import date

import pytest

from studio.agents.registry import load_roles
from studio.medallion.layers import bronze_path, can_write, gold_path, layer_of
from studio.models import Layer, Role, TaskGraph, TaskSpec
from studio.orchestrator import dag
from studio.platforms import platforms, routing


def _g(*tasks: TaskSpec) -> TaskGraph:
    return TaskGraph(deliverable_id="dlv_1", tasks=list(tasks))


def T(i: str, role: Role = Role.STORY_EDITOR, deps: list[str] | None = None) -> TaskSpec:
    return TaskSpec(id=i, role=role, objective=i, depends_on=deps or [])


def test_waves_parallelize_independent_tasks():
    g = _g(T("edit"), T("color", Role.COLORIST, ["edit"]), T("audio", Role.SOUND_DESIGNER, ["edit"]),
           T("copy", Role.SOCIAL_STRATEGIST), T("render", deps=["color", "audio"]))
    assert dag.topo_order(g) == [["copy", "edit"], ["audio", "color"], ["render"]]
    assert {t.id for t in dag.leaves(g)} == {"copy", "render"}


def test_cycle_detected():
    with pytest.raises(dag.InvalidGraph):
        dag.validate(_g(T("a", deps=["b"]), T("b", deps=["a"])))


def test_unknown_dependency():
    with pytest.raises(dag.InvalidGraph):
        dag.validate(_g(T("a", deps=["zzz"])))


def test_medallion_paths_and_policy():
    p = bronze_path("Trail X", date(2026, 11, 12), "FX3 A", "A001.mov")
    assert p == "bronze/trail-x/2026-11-12/fx3-a/A001.mov"
    assert layer_of(p) is Layer.BRONZE
    assert can_write("data-wrangler", p) and not can_write("story-editor", p)
    g = gold_path("cmp", "dlv_1", 1, "tiktok", "master.mp4")
    assert can_write("qa-supervisor", g) and not can_write("genai-artist", g)


def test_every_role_has_definition_and_routing():
    roles = load_roles()
    for r in Role:
        assert r.value in roles, f"falta .claude/agents/{r.value}.md"
        assert r.value in routing()["roles"], f"falta routing para {r.value}"


def test_role_skills_exist():
    from studio.config import get_settings
    skills_dir = get_settings().repo_root / ".claude" / "skills"
    for role in load_roles().values():
        for s in role.skills:
            assert (skills_dir / s / "SKILL.md").exists(), f"{role.name}: skill '{s}' no existe"


def test_platform_specs_complete():
    for name, spec in platforms().items():
        for key in ("aspect", "resolution", "loudness_lufs", "true_peak_dbtp", "codec"):
            assert key in spec, f"{name} sin {key}"


def test_comfy_template_render():
    from studio.integrations.comfyui import render_template
    g = render_template("txt2img_basic", {"prompt": "trail runner at dawn", "seed": 7})
    assert g["6"]["inputs"]["text"] == "trail runner at dawn"
    assert g["3"]["inputs"]["seed"] == 7
