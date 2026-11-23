"""Guardarraíles del grafismo: skills de terceros fijadas y aisladas en tool-*, roles coherentes."""

import json
import re

from studio.agents.registry import load_roles
from studio.config import get_settings
from studio.platforms import routing

SKILLS = get_settings().repo_root / ".claude" / "skills"


def _vendor_dirs():
    return sorted(p for p in SKILLS.rglob("vendor") if p.is_dir())


def test_vendored_skills_are_pinned_and_licensed():
    assert _vendor_dirs(), "no hay skills de terceros vendorizadas"
    for v in _vendor_dirs():
        lock = json.loads((v.parent / "vendor.lock.json").read_text(encoding="utf-8"))
        assert re.fullmatch(r"[0-9a-f]{7,40}", lock["commit"]), f"{v.parent.name}: commit sin fijar"
        assert lock["license"] in {"MIT", "Apache-2.0"}, f"{v.parent.name}: licencia no aprobada"
        assert (v.parent / lock["license_file"]).exists(), f"{v.parent.name}: falta el fichero de licencia"
        for name in lock["skills"]:
            assert (v / name / "SKILL.md").exists(), f"{v.parent.name}: falta vendor/{name}/SKILL.md"


def test_vendored_skills_live_only_in_tool_dirs():
    for v in _vendor_dirs():
        rel = v.relative_to(SKILLS).parts
        assert rel[0].startswith("tool-") and len(rel) == 2, f"código de terceros fuera de tool-*: {v}"


def test_every_skill_dir_has_skill_md():
    for d in SKILLS.iterdir():
        assert d.is_dir() and (d / "SKILL.md").exists(), f".claude/skills/{d.name} no es una skill"


def test_motion_designer_runs_in_cluster_without_nle():
    r = routing()["roles"]["motion-designer"]
    assert r["queue"] != get_settings().queue_resolve and "davinci-resolve" not in r["mcp"]
    assert "capabilities" in r["mcp"]
    skills = load_roles()["motion-designer"].skills
    assert {"motion-graphics-overlay", "tool-reelkit"} <= set(skills)
    assert not any(s.startswith("tool-davinci") for s in skills)
