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


class _Resp:
    def __init__(self, code):
        self.status_code = code


@pytest.mark.parametrize(("code", "status"), [(200, "ok"), (401, "fail")])
def test_llm_auth_checks_key_without_leaking_it(monkeypatch, code, status):
    async def fake_http(url, **kw):
        assert kw["headers"]["x-api-key"] == "sk-ant-secreta-123"
        return _Resp(code)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secreta-123")
    monkeypatch.setattr(checks, "_http", fake_http)
    [c] = asyncio.run(checks.check_llm_auth(get_settings()))
    assert c.status == status and "secreta" not in c.model_dump_json()


@pytest.mark.parametrize(("code", "status"), [(200, "ok"), (401, "fail")])
def test_subscription_auth_checks_token_without_leaking_it(monkeypatch, code, status):
    from studio.config import Settings

    async def fake_http(url, **kw):
        assert kw["headers"]["authorization"] == "Bearer token-de-prueba-secreto"
        assert "x-api-key" not in kw["headers"]
        return _Resp(code)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-otra")
    monkeypatch.setattr(checks, "_http", fake_http)
    s = Settings(llm_provider="subscription", claude_oauth_token="token-de-prueba-secreto")
    [c] = asyncio.run(checks.check_llm_auth(s))
    assert c.status == status and "secreto" not in c.model_dump_json()
    [cfg] = checks.check_llm(s)
    assert cfg.status == "ok" and "secreto" not in cfg.model_dump_json()


def test_llm_auth_skipped_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    [c] = asyncio.run(checks.check_llm_auth(get_settings()))
    assert c.status == "skip"


META_GPU = {"needed_by": ["gen.video · comfy-local"], "required": True}


def test_queue_severity_only_fails_when_production_is_blocked():
    from studio.ops.temporal import queue_status

    assert queue_status("comfy-video", META_GPU, pollers=1, backlog=0, backlog_age_s=0)[0] == "ok"
    # sin GPU y sin trabajo esperando: capacidad no disponible, no un fallo
    st, summary, _ = queue_status("comfy-video", META_GPU, pollers=0, backlog=0, backlog_age_s=0)
    assert st == "warn" and "gen.video" in summary
    # trabajo esperando sin worker: bloquea
    assert queue_status("comfy-video", META_GPU, pollers=0, backlog=3, backlog_age_s=900)[0] == "fail"
    # núcleo sin worker: nada avanza
    assert queue_status("studio-agents", {"needed_by": [], "required": True}, 0, 0, 0)[0] == "fail"
    # worker que no da abasto
    assert queue_status("comfy-video", META_GPU, pollers=1, backlog=5, backlog_age_s=900)[0] == "warn"
    assert queue_status("gen-cloud", {"needed_by": ["x"], "required": False}, 0, 0, 0)[0] == "warn"


def test_diagnose_prefers_deployment_api(monkeypatch):
    remote = checks.Report(
        status="warn",
        at="t",
        duration_ms=1,
        counts={"ok": 0, "warn": 1, "fail": 0, "skip": 0},
        checks=[Check(id="x", area="llm", status="warn", summary="")],
    )

    async def from_api(url):
        return remote

    monkeypatch.setattr(checks, "report_from_api", from_api)
    rep, origin = asyncio.run(checks.diagnose())
    assert origin.startswith("api") and rep.status == "warn"


def test_diagnose_falls_back_to_local(monkeypatch):
    async def none(url):
        return None

    monkeypatch.setattr(checks, "report_from_api", none)
    monkeypatch.setattr(checks, "ASYNC", [_offline])
    rep, origin = asyncio.run(checks.diagnose())
    assert origin == "local" and rep.status == "fail"
    with pytest.raises(RuntimeError):
        asyncio.run(checks.diagnose("api"))


def test_pod_problem_ignores_old_restarts(monkeypatch):
    import json as _json

    pod = {
        "metadata": {"name": "lakefs-1", "labels": {"app": "lakefs"}},
        "status": {
            "phase": "Running",
            "containerStatuses": [
                {
                    "ready": True,
                    "restartCount": 3,
                    "state": {"running": {}},
                    "lastState": {"terminated": {"reason": "Error"}},
                }
            ],
        },
    }
    monkeypatch.setattr(k8s, "_kubectl", lambda *a, **kw: (True, _json.dumps({"items": [pod]})))
    [row] = k8s.pods()["pods"]
    assert row["problem"] == "" and row["last_restart_reason"] == "Error" and row["restarts"] == 3


def test_live_workers_ignores_dead_pods():
    from datetime import UTC, datetime, timedelta

    from studio.ops.temporal import live_workers

    now = datetime(2026, 11, 24, 8, 3, tzinfo=UTC)
    iso = lambda s: (now - timedelta(seconds=s)).isoformat()  # noqa: E731
    d = {
        "workflow": {
            "pollers": [
                {"identity": "1@nuevo", "last_access": iso(5)},
                {"identity": "1@viejo", "last_access": iso(200)},
            ]
        },
        "activity": {"pollers": [{"identity": "1@nuevo", "last_access": iso(2)}]},
    }
    assert live_workers(d, now) == 1


def test_litellm_auth_checks_proxy_and_models(monkeypatch):
    from studio.config import Settings
    s = Settings(llm_provider="litellm", litellm_base_url="https://llm.example.com", litellm_api_key="sk-proxy",
                 default_model="claude-sonnet-5-5", planning_model="claude-opus-5-5")
    seen = {}

    class R:
        def __init__(self, code, ids):
            self.status_code, self._ids = code, ids

        def json(self):
            return {"data": [{"id": i} for i in self._ids]}

    def fake(code, ids):
        async def _f(url, **kw):
            seen.update(url=url, auth=kw["headers"]["Authorization"])
            return R(code, ids)
        return _f

    monkeypatch.setattr(checks, "_http", fake(200, ["claude-sonnet-5-5", "claude-opus-5-5"]))
    [c] = asyncio.run(checks.check_llm_auth(s))
    assert c.status == "ok" and seen == {"url": "https://llm.example.com/v1/models", "auth": "Bearer sk-proxy"}
    monkeypatch.setattr(checks, "_http", fake(200, ["claude-sonnet-5-5"]))
    [c] = asyncio.run(checks.check_llm_auth(s))
    assert c.status == "fail" and "claude-opus-5-5" in c.summary
    monkeypatch.setattr(checks, "_http", fake(401, []))
    [c] = asyncio.run(checks.check_llm_auth(s))
    assert c.status == "fail" and "sk-proxy" not in c.model_dump_json()
