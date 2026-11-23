"""Capa de operación (studio.ops): comprobaciones, diagnóstico de activities, kubectl seguro, MCP y API."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from studio.config import get_settings
from studio.ops import checks, k8s
from studio.ops.checks import Check, run_checks, worst
from studio.ops.temporal import _diagnose, expected_queues


def test_worst_status():
    mk = lambda s: Check(id=s, area="config", status=s, summary="")  # noqa: E731
    assert worst([]) == "ok"
    assert worst([mk("ok"), mk("skip")]) == "ok"
    assert worst([mk("ok"), mk("warn")]) == "warn"
    assert worst([mk("warn"), mk("fail"), mk("ok")]) == "fail"


def test_config_checks_pass_on_repo():
    got = {c.id: c for c in checks.check_config(get_settings())}
    assert got["config.load"].status == "ok"
    assert got["config.references"].status == "ok", got["config.references"].detail
    assert "txt2img_basic" in got["config.templates"].detail["generation"]


def test_config_detects_broken_reference(monkeypatch):
    from studio import platforms

    caps = platforms.capabilities()
    broken = {**caps, "gen.image": {**caps["gen.image"], "default_provider": "no-existe"}}
    monkeypatch.setattr(platforms, "capabilities", lambda: broken)
    got = {c.id: c for c in checks.check_config(get_settings())}
    assert got["config.references"].status == "fail"
    assert any("no-existe" in p for p in got["config.references"].detail["problems"])


def test_llm_check_never_leaks_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-super-secreta")
    [c] = checks.check_llm(get_settings())
    assert "sk-ant" not in c.model_dump_json()
    assert c.detail["credentials_in_this_process"] is True


def test_expected_queues_marks_required():
    q = expected_queues()
    assert q["studio-agents"]["required"] is True
    assert q["comfy-video"]["required"] is True  # proveedor por defecto de gen.video
    assert "runpod" not in " ".join(q)  # proveedores sin configurar no cuentan


def test_diagnose_pending_activities():
    nobody = {"state": "SCHEDULED", "waiting_s": 900, "attempt": 1, "last_failure": ""}
    looping = {"state": "STARTED", "waiting_s": 10, "attempt": 7, "last_failure": "ComfyUI 500"}
    fine = {"state": "STARTED", "waiting_s": 10, "attempt": 1, "last_failure": ""}
    assert "falta un worker" in _diagnose(nobody)
    assert "ComfyUI 500" in _diagnose(looping)
    assert _diagnose(fine) == ""


@pytest.mark.parametrize("bad", ["--all", "-n", "a;rm", "x y", "../etc"])
def test_k8s_rejects_option_injection(bad):
    with pytest.raises(ValueError):
        k8s.logs(bad)
    with pytest.raises(ValueError):
        k8s.pods(bad)


def test_k8s_overlays_and_unknown_render():
    names = {o["name"] for o in k8s.overlays()}
    assert {"dev", "cloud", "onprem", "hybrid"} <= names
    with pytest.raises(ValueError):
        k8s.render("no-existe")


async def _offline(_s):
    return [Check(id="temporal.connect", area="temporal", status="fail", summary="Temporal no responde")]


def test_run_checks_without_network(monkeypatch):
    monkeypatch.setattr(checks, "ASYNC", [_offline])
    r = asyncio.run(run_checks())
    assert r.status == "fail" and r.counts["fail"] >= 1
    only = asyncio.run(run_checks({"config"}))
    assert {c.area for c in only.checks} == {"config"}


def test_ops_mcp_tools_registered():
    from studio.mcp import ops_server

    names = {t.name for t in asyncio.run(ops_server.server.list_tools())}
    assert {"doctor", "queues", "stuck", "explain_workflow", "k8s_pods", "k8s_logs"} <= names
    summary = ops_server.settings_summary()
    assert not any(w in k for k in summary for w in ("secret", "password", "api_key"))
    assert "studio:studio" not in summary["database_url"]


def test_api_ops_health(monkeypatch):
    from studio.api import main

    monkeypatch.setattr(checks, "ASYNC", [_offline])
    main.state["studio"] = object()
    with TestClient(main.app) as c:
        body = c.get("/ops/health").json()
        assert body["status"] == "fail" and any(x["id"] == "temporal.connect" for x in body["checks"])
        assert all(x["area"] == "config" for x in c.get("/ops/health", params={"area": "config"}).json()["checks"])
    main.state.clear()
