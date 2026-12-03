"""Elección de proveedor, plantillas multi-proveedor y clientes de Higgsfield / RunPod (HTTP simulado)."""

import base64
import json

import httpx
import pytest

from studio.config import get_settings
from studio.integrations.higgsfield import Higgsfield, HiggsfieldError, build_body, check_status, output_urls
from studio.integrations.runpod import RunPodComfy, RunPodError
from studio.integrations.templates import implementations, list_templates
from studio.platforms import choose_route


async def _nosleep(_s: float) -> None:
    return None


@pytest.fixture
def cloud(monkeypatch):
    """Higgsfield y RunPod configurados (sin tocar red)."""
    s = get_settings()
    for k, v in {"higgsfield_api_key_id": "kid", "higgsfield_api_key_secret": "ksec", "runpod_api_key": "rp",
                 "runpod_endpoint_image": "ep-img", "runpod_endpoint_video": "ep-vid",
                 "higgsfield_enabled": True, "runpod_enabled": True}.items():
        monkeypatch.setattr(s, k, v)
    return s


@pytest.fixture
def no_cloud(monkeypatch):
    s = get_settings()
    for k in ("higgsfield_api_key_id", "higgsfield_api_key_secret", "runpod_api_key", "runpod_endpoint_image",
              "runpod_endpoint_video", "comfyui_remote_url"):
        monkeypatch.setattr(s, k, "")
    for k in ("higgsfield_enabled", "runpod_enabled"):
        monkeypatch.setattr(s, k, False)
    return s


# ------------------------------------------------------------------ plantillas
def test_logical_template_has_both_implementations():
    impls = implementations()
    assert set(impls["txt2img_basic"]) == {"comfyui", "higgsfield"}
    assert "broll_i2v" not in impls            # ejemplo sin `model`: no se ofrece hasta completarlo
    t = list_templates()["txt2img_basic"]
    assert t["family"] == "image" and t["implementations"] == ["comfyui", "higgsfield"]
    assert "prompt" in t["params"] and "target" not in t["params"]["prompt"]


# ------------------------------------------------------------------ elección de proveedor
def test_default_is_own_gpu_and_never_a_paid_provider(cloud):
    r = choose_route("gen.image", template="txt2img_basic")
    assert r["provider"] == "comfy-local" and r["reason"] == "default" and not r["paid"]
    assert r["overflow"]["provider"] == "runpod-serverless" and r["overflow"]["queue"] == "gen-cloud"


def test_priority_explicit_campaign_role(cloud, monkeypatch):
    assert choose_route("gen.image", explicit="higgsfield", campaign={"gen.image": "comfy-local"},
                        template="txt2img_basic")["reason"] == "explicit"
    r = choose_route("gen.image", campaign={"gen.image": "higgsfield"}, template="txt2img_basic")
    assert (r["provider"], r["reason"], r["overflow"]) == ("higgsfield", "campaign", None)   # de pago: sin desborde
    from studio import platforms
    roles = json.loads(json.dumps(platforms.routing()))
    roles["roles"]["genai-artist"]["providers"] = {"gen.image": "higgsfield"}
    monkeypatch.setattr(platforms, "routing", lambda: roles)
    assert choose_route("gen.image", role="genai-artist", template="txt2img_basic")["reason"] == "role"


def test_unconfigured_or_unimplemented_providers_are_skipped(no_cloud):
    r = choose_route("gen.image", campaign={"gen.image": "higgsfield"}, template="txt2img_basic")
    assert r["provider"] == "comfy-local" and r["overflow"] is None      # sin claves: ni Higgsfield ni desborde
    with pytest.raises(ValueError, match="no está configurado"):
        choose_route("gen.image", explicit="higgsfield", template="txt2img_basic")


def test_explicit_provider_must_implement_template(cloud, tmp_path, monkeypatch):
    from studio.integrations import templates
    real = templates.implementations()
    monkeypatch.setattr(templates, "implementations", lambda: {**real, "solo_comfy": {"comfyui": {"family": "image"}}})
    with pytest.raises(ValueError, match="no implementa"):
        choose_route("gen.image", explicit="higgsfield", template="solo_comfy")
    r = choose_route("gen.image", campaign={"gen.image": "higgsfield"}, template="solo_comfy")
    assert r["provider"] == "comfy-local"


# ------------------------------------------------------------------ Higgsfield
def test_build_body_and_outputs():
    m = {"fixed": {"resolution": "1080p"}, "params": {"prompt": {"target": "prompt", "required": True},
                                                      "dur": {"target": "settings.duration", "default": 5}}}
    assert build_body(m, {"prompt": "x"}) == {"resolution": "1080p", "prompt": "x", "settings": {"duration": 5}}
    with pytest.raises(HiggsfieldError):
        build_body(m, {})
    st = {"status": "completed", "images": [{"url": "https://c/a.png"}], "video": {"url": "https://c/v.mp4"}}
    assert output_urls(st) == [("image", "https://c/a.png"), ("video", "https://c/v.mp4")]
    with pytest.raises(HiggsfieldError) as e:
        check_status({"status": "nsfw"})
    assert e.value.kind == "nsfw" and not e.value.retryable


@pytest.mark.asyncio
async def test_higgsfield_submit_waits_on_429_with_same_key_then_polls(cloud):
    calls: list[tuple[str, str, dict]] = []
    polls = iter([{"status": "queued"}, {"status": "in_progress"},
                  {"status": "completed", "images": [{"url": "https://cdn/x.png"}], "expires_at": "t"}])
    first = {"done": False}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, dict(req.headers)))
        if req.method == "POST" and req.url.path == "/higgsfield-ai/soul/v2/standard":
            if not first["done"]:
                first["done"] = True
                return httpx.Response(429, headers={"Retry-After": "3"}, json={"code": "account_queue_full"})
            return httpx.Response(200, json={"request_id": "r1", "status": "queued",
                                             "status_url": "https://api.higgsfield.ai/requests/r1/status",
                                             "cancel_url": "https://api.higgsfield.ai/requests/r1/cancel"})
        if req.url.path == "/requests/r1/status":
            return httpx.Response(200, json=next(polls))
        return httpx.Response(404)

    hf = Higgsfield(transport=httpx.MockTransport(handler), sleep=_nosleep)
    req = await hf.submit("higgsfield-ai/soul/v2/standard", {"prompt": "p"}, "job-1")
    st = await hf.wait(req["status_url"])
    posts = [c for c in calls if c[0] == "POST"]
    assert len(posts) == 2 and {p[2]["idempotency-key"] for p in posts} == {"job-1"}
    assert posts[0][2]["authorization"] == "Key kid:ksec"
    assert st["status"] == "completed"


@pytest.mark.asyncio
async def test_higgsfield_upload_does_not_leak_credentials(cloud, tmp_path):
    seen: dict[str, dict] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen[req.url.host + req.url.path] = dict(req.headers)
        if req.url.path == "/files/generate-upload-url":
            assert json.loads(req.content) == {"content_type": "image/png"}
            return httpx.Response(200, json={"upload_url": "https://s3.example/up", "public_url": "https://cdn/in.png",
                                             "upload_headers": {"Content-Type": "image/png", "x-amz-tagging": "t"}})
        return httpx.Response(200)

    f = tmp_path / "in.png"
    f.write_bytes(b"png")
    url = await Higgsfield(transport=httpx.MockTransport(handler), sleep=_nosleep).upload(f)
    assert url == "https://cdn/in.png"
    assert "authorization" not in seen["s3.example/up"] and seen["s3.example/up"]["x-amz-tagging"] == "t"


@pytest.mark.asyncio
async def test_higgsfield_auth_and_balance_errors_are_not_retryable(cloud):
    for code, kind in ((401, "config"), (402, "budget")):
        hf = Higgsfield(transport=httpx.MockTransport(lambda r, c=code: httpx.Response(c, json={})), sleep=_nosleep)
        with pytest.raises(HiggsfieldError) as e:
            await hf.submit("m/x", {}, "k")
        assert not e.value.retryable and e.value.kind == kind


def test_higgsfield_needs_keys(no_cloud):
    with pytest.raises(HiggsfieldError, match="sin claves"):
        Higgsfield()


# ------------------------------------------------------------------ RunPod Serverless
@pytest.mark.asyncio
async def test_runpod_run_wait_and_save_base64_and_url(cloud, tmp_path):
    png = base64.b64encode(b"\x89PNG").decode()
    states = iter([{"status": "IN_QUEUE"}, {"status": "COMPLETED", "output": {"images": [
        {"filename": "a.png", "type": "base64", "data": png},
        {"filename": "b.mp4", "type": "s3_url", "data": "https://bucket.example/b.mp4"}]}}])
    first = {"run": True}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v2/ep-img/run":
            if first["run"]:                      # 429 en /run: se reintenta, no tumba el job
                first["run"] = False
                return httpx.Response(429)
            body = json.loads(req.content)
            assert body["input"]["workflow"] == {"1": {}} and req.headers["authorization"] == "Bearer rp"
            return httpx.Response(200, json={"id": "j1", "status": "IN_QUEUE"})
        if req.url.path == "/v2/ep-img/status/j1":
            return httpx.Response(200, json=next(states))
        if req.url.host == "bucket.example":
            return httpx.Response(200, content=b"mp4")
        return httpx.Response(404)

    rp = RunPodComfy("ep-img", transport=httpx.MockTransport(handler), sleep=_nosleep)
    jid = await rp.run({"1": {}}, [])
    st = await rp.wait(jid)
    files = await rp.save_outputs(st["output"], tmp_path)
    assert [f.name for f in files] == ["a.png", "b.mp4"] and files[0].read_bytes() == b"\x89PNG"


@pytest.mark.asyncio
async def test_runpod_wait_returns_terminal_failures(cloud):
    rp = RunPodComfy("ep", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"status": "FAILED", "error": "oom"})), sleep=_nosleep)
    assert (await rp.wait("j"))["status"] == "FAILED"
    rp = RunPodComfy("ep", transport=httpx.MockTransport(lambda r: httpx.Response(403)), sleep=_nosleep)
    with pytest.raises(RunPodError) as e:
        await rp.wait("j")
    assert not e.value.retryable


# ------------------------------------------------------------------ activity de Higgsfield (dinero)
class _FakeStore:
    def __init__(self) -> None:
        self.saved: list[str] = []

    def get_file(self, ref, dest):
        dest.write_bytes(b"img")
        return dest

    def put_file(self, local, path, branch, kind, meta):
        from studio.models import AssetRef
        self.saved.append(path)
        return AssetRef(layer="silver", path=path, branch=branch, kind=kind, meta=meta)

    def commit(self, *a, **k):
        return "c"


def _hf_activity(monkeypatch, cloud, statuses, posts, *, details=None):
    """Ejecuta higgsfield_generate con HTTP simulado. `statuses`: estados por request_id."""
    from temporalio.testing import ActivityEnvironment

    from studio.edge import cloud_gen_worker as cg
    from studio.models import CapabilityJob

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path.startswith("/higgsfield-ai/"):
            key = req.headers["idempotency-key"]
            posts.append(key)
            rid = f"r-{key}"
            return httpx.Response(200, json={"request_id": rid, "status": "queued",
                                             "status_url": f"https://api.higgsfield.ai/requests/{rid}/status",
                                             "cancel_url": f"https://api.higgsfield.ai/requests/{rid}/cancel"})
        if req.url.path.endswith("/status"):
            rid = req.url.path.split("/")[2]
            return httpx.Response(200, json=statuses[rid])
        if req.url.path.endswith("/cancel"):
            posts.append("CANCEL")
            return httpx.Response(200)
        if req.url.host == "cdn":
            return httpx.Response(200, content=b"png")
        return httpx.Response(404)

    store = _FakeStore()
    monkeypatch.setattr(cg, "MediaStore", lambda: store)
    monkeypatch.setattr(cg, "Higgsfield", lambda: Higgsfield(transport=httpx.MockTransport(handler), sleep=_nosleep))
    monkeypatch.setattr(cg, "_hf_slots", None)
    env = ActivityEnvironment()
    if details is not None:
        env.info = env.info.__class__(**{**env.info.__dict__, "heartbeat_details": details})
    job = CapabilityJob(id="job_1", capability="gen.image", provider="higgsfield", project="p",
                        params={"template": "txt2img_basic", "params": {"prompt": "x"}, "asset_id": "a1"})
    return env, job, store, cg


DONE = {"status": "completed", "images": [{"url": "https://cdn/x.png"}]}


@pytest.mark.asyncio
async def test_higgsfield_failed_generation_regenerates_with_new_key(monkeypatch, cloud):
    posts: list[str] = []
    env, job, store, cg = _hf_activity(monkeypatch, cloud, {"r-job_1-0": {"status": "failed", "error": "x"},
                                                            "r-job_1-1": DONE}, posts)
    res = await env.run(cg.higgsfield_generate, job)
    assert posts == ["job_1-0", "job_1-1"] and res.detail["generations"] == 2 and store.saved


@pytest.mark.asyncio
async def test_higgsfield_resume_after_crash_does_not_resubmit(monkeypatch, cloud):
    posts: list[str] = []
    req = {"request_id": "r-job_1-0", "status_url": "https://api.higgsfield.ai/requests/r-job_1-0/status",
           "cancel_url": "https://api.higgsfield.ai/requests/r-job_1-0/cancel"}
    env, job, _store, cg = _hf_activity(monkeypatch, cloud, {"r-job_1-0": DONE}, posts,
                                        details=[{"gen": 0, "req": req}])
    res = await env.run(cg.higgsfield_generate, job)
    assert posts == [] and res.detail["request_id"] == "r-job_1-0"


@pytest.mark.asyncio
async def test_higgsfield_nsfw_is_not_retried(monkeypatch, cloud):
    from temporalio.exceptions import ApplicationError
    posts: list[str] = []
    env, job, _store, cg = _hf_activity(monkeypatch, cloud, {"r-job_1-0": {"status": "nsfw"}}, posts)
    with pytest.raises(ApplicationError) as e:
        await env.run(cg.higgsfield_generate, job)
    assert e.value.type == "ContentRejected" and e.value.non_retryable and posts == ["job_1-0"]


async def _cancel_during_generation(monkeypatch, cloud, details) -> list[str]:
    import asyncio as aio

    from temporalio.exceptions import ApplicationError

    from studio.config import get_settings
    posts: list[str] = []
    env, job, _store, cg = _hf_activity(monkeypatch, cloud, {"r-job_1-0": {"status": "in_progress"}}, posts)
    real = cg.Higgsfield

    async def tick(_s: float) -> None:
        await aio.sleep(0.001)          # cede el control: la generación sigue "en curso"
    monkeypatch.setattr(cg, "Higgsfield", lambda: (lambda h: (setattr(h, "_sleep", tick), h)[1])(real()))
    assert get_settings().higgsfield_api_key_id
    task = aio.create_task(env.run(cg.higgsfield_generate, job))
    for _ in range(200):                # espera a que la petición exista y se esté sondeando
        await aio.sleep(0.005)
        if posts:
            break
    assert posts == ["job_1-0"]
    env.cancel(details)
    with pytest.raises((aio.CancelledError, ApplicationError)) as e:
        await task
    posts.append(f"RAISED:{type(e.value).__name__}:{getattr(e.value, 'type', '')}")
    return posts


@pytest.mark.asyncio
async def test_worker_timeout_does_not_cancel_paid_request(monkeypatch, cloud):
    """Timeout de heartbeat / reinicio: el reintento retoma la petición; no se cancela en Higgsfield."""
    from temporalio.activity import ActivityCancellationDetails
    posts = await _cancel_during_generation(monkeypatch, cloud, ActivityCancellationDetails(timed_out=True))
    assert "CANCEL" not in posts and posts[-1] == "RAISED:CancelledError:"


@pytest.mark.asyncio
async def test_worker_shutdown_is_a_retryable_failure(monkeypatch, cloud):
    """Apagado del worker: fallo reintentable (otro worker retoma desde el heartbeat), sin cancelar."""
    from temporalio.activity import ActivityCancellationDetails
    posts = await _cancel_during_generation(monkeypatch, cloud, ActivityCancellationDetails(worker_shutdown=True))
    assert "CANCEL" not in posts and posts[-1] == "RAISED:ApplicationError:WorkerShutdown"


@pytest.mark.asyncio
async def test_workflow_cancel_cancels_provider_request(monkeypatch, cloud):
    from temporalio.activity import ActivityCancellationDetails
    posts = await _cancel_during_generation(monkeypatch, cloud, ActivityCancellationDetails(cancel_requested=True))
    assert posts[-2:] == ["CANCEL", "RAISED:CancelledError:"]


# ------------------------------------------------------------------ Claude vía Bedrock / Vertex
def test_llm_env_and_checks():
    from studio import llm
    from studio.config import Settings
    assert llm.llm_env(Settings(llm_provider="anthropic")) == {}
    assert llm.llm_env(Settings(llm_provider="bedrock", aws_region="eu-west-1")) == {
        "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_REGION": "eu-west-1"}
    env = llm.llm_env(Settings(llm_provider="vertex", vertex_project_id="p", vertex_region="eu"))
    assert env == {"CLAUDE_CODE_USE_VERTEX": "1", "CLOUD_ML_REGION": "eu", "ANTHROPIC_VERTEX_PROJECT_ID": "p"}
    assert any(i.startswith("ERROR") for i in llm.check(Settings(llm_provider="vertex")))
    assert any("no parece un id de Bedrock" in i for i in llm.check(Settings(llm_provider="bedrock")))
    assert not [i for i in llm.check(Settings(llm_provider="bedrock", default_model="eu.anthropic.claude-sonnet-5-5",
                                              planning_model="eu.anthropic.claude-opus-5-5")) if "id" in i]
    assert any(i.startswith("ERROR") for i in llm.check(Settings(llm_provider="openai")))


def test_agent_options_carry_llm_platform(monkeypatch):
    from studio.agents.registry import get_role
    from studio.agents.runtime import build_options
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "bedrock")
    monkeypatch.setattr(s, "aws_region", "eu-west-1")
    assert build_options(get_role("colorist"), None).env["CLAUDE_CODE_USE_BEDROCK"] == "1"


# ------------------------------------------------------------------ Temporal con TLS (híbrido)
def test_temporal_connect_kwargs(tmp_path):
    from studio.config import Settings
    from studio.orchestrator.worker import connect_kwargs
    assert connect_kwargs(Settings()) == {}
    assert connect_kwargs(Settings(temporal_api_key="k")) == {"api_key": "k", "tls": True}
    cert = tmp_path / "c.pem"
    cert.write_text("-----BEGIN CERTIFICATE-----\nfile\n")
    tls = connect_kwargs(Settings(temporal_tls_cert=str(cert), temporal_tls_key="-----BEGIN KEY-----\ninline\n",
                                  temporal_tls_server_name="t.internal"))["tls"]
    assert tls.client_cert.startswith(b"-----BEGIN CERTIFICATE") and b"inline" in tls.client_private_key
    assert tls.domain == "t.internal"


def test_provider_flags_come_from_config_not_keys():
    """La API y los agentes no ven las claves: el indicador del ConfigMap basta para ofrecer el proveedor."""
    from studio.config import Settings
    assert Settings(higgsfield_enabled=True).higgsfield_enabled          # sin claves en este pod
    assert Settings(higgsfield_api_key_id="a", higgsfield_api_key_secret="b").higgsfield_enabled   # compose
    assert not Settings().higgsfield_enabled and not Settings().runpod_enabled


# ------------------------------------------------------------------ acabado sin NLE (ADR-0009)
def test_finishing_without_resolve_runs_in_cluster(monkeypatch):
    from studio.config import get_settings
    from studio.platforms import queue_for_role
    monkeypatch.setattr(get_settings(), "resolve_enabled", False)
    assert choose_route("timeline.conform")["provider"] == "ffmpeg"
    assert choose_route("render.master")["provider"] == "ffmpeg"
    assert {queue_for_role(r) for r in ("colorist", "sound-designer", "finishing-editor")} == {"studio-agents"}
    with pytest.raises(ValueError):
        choose_route("timeline.conform", explicit="resolve")
    monkeypatch.setattr(get_settings(), "resolve_enabled", True)
    assert queue_for_role("colorist") == "resolve-edge"
    # los jobs de Resolve van a su cola (resolve-jobs); resolve-edge queda para los agentes (ADR-0010)
    assert choose_route("timeline.conform", explicit="resolve")["queue"] == "resolve-jobs"


def test_litellm_is_its_own_provider_and_never_sends_the_anthropic_key(monkeypatch):
    from studio import llm
    from studio.config import Settings
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-real")
    s = Settings(llm_provider="litellm", litellm_base_url="https://llm.example.com/", litellm_api_key="sk-proxy")
    env = llm.llm_env(s)
    assert env == {"ANTHROPIC_BASE_URL": "https://llm.example.com", "ANTHROPIC_AUTH_TOKEN": "sk-proxy",
                   "ANTHROPIC_API_KEY": "sk-proxy"}
    assert not [i for i in llm.check(s) if i.startswith("ERROR")]
    assert any(i.startswith("ERROR") for i in llm.check(Settings(llm_provider="litellm")))
    assert any("presupuesto" in i for i in llm.check(s.model_copy(update={"default_model": "mi-alias"})))
    assert llm.llm_env(Settings(llm_provider="anthropic", litellm_api_key="sk-proxy")) == {}   # no se mezclan


def test_subscription_uses_the_oauth_token_and_never_the_api_key(monkeypatch):
    from studio import llm
    from studio.agents.registry import get_role
    from studio.agents.runtime import build_options
    from studio.config import Settings
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-real")
    env = llm.llm_env(Settings(llm_provider="subscription", claude_oauth_token="token-de-prueba"))
    # La clave de API se vacía: Claude Code la usaría antes que el token y cobraría por API
    assert env == {"CLAUDE_CODE_OAUTH_TOKEN": "token-de-prueba", "ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}
    assert any(i.startswith("ERROR") for i in llm.check(Settings(llm_provider="subscription")))
    assert not llm.check(Settings(llm_provider="subscription", claude_oauth_token="t"))
    # Las dos credenciales conviven: con anthropic el token no llega al agente
    assert llm.llm_env(Settings(llm_provider="anthropic", claude_oauth_token="t")) == {}
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "subscription")
    monkeypatch.setattr(s, "claude_oauth_token", "token-de-prueba")
    opts = build_options(get_role("colorist"), None).env
    assert opts["CLAUDE_CODE_OAUTH_TOKEN"] == "token-de-prueba" and opts["ANTHROPIC_API_KEY"] == ""
