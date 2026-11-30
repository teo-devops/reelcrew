"""Playground: sesiones en la rama de la persona, runs solo con plantillas aprobadas, proveedores de pago con
confirmación, estilo de marca en el prompt, specs de mockup desde platforms.yaml y promoción a campaña
(solo silver de la rama de la campaña)."""

import json

import pytest
from fastapi.testclient import TestClient
from test_voice import _MemStore

from studio.api import deps, main
from studio.platforms import platforms


class _Studio:
    def __init__(self):
        self.jobs = []

    async def submit_job(self, job):
        self.jobs.append(job)
        return f"job-{len(self.jobs)}"

    async def get_job(self, wid, wait_s=0):
        return {"job": wid, "status": "COMPLETED", "result": {"outputs": [
            {"layer": "silver", "path": f"silver/_playground/x/{wid}.png", "kind": "image"}]}}

    async def status(self, campaign_id):
        if campaign_id != "cmp-1":
            from temporalio.service import RPCError, RPCStatusCode
            raise RPCError("nf", RPCStatusCode.NOT_FOUND, b"")
        return {"videos": [{"id": "v1"}], "generation_providers": {}}


@pytest.fixture
def api(monkeypatch):
    from studio.api.routers import brand, playground

    store = _MemStore()
    store.s = type("S", (), {"lakefs_main_branch": "main"})()
    store.ensure_branch = lambda branch, source=None: None
    store.merge = lambda source, dest=None, message="": ""
    store.put_json = lambda data, path, branch: store.objs.__setitem__((branch, path), json.dumps(data).encode())
    for mod in (deps, playground, brand):
        monkeypatch.setattr(mod, "store", lambda: store)
    monkeypatch.setattr(brand, "_store_or_none", lambda: store)
    fake = _Studio()
    main.state["studio"] = fake
    with TestClient(main.app, headers={"x-studio-user": "Ana"}) as c:
        c.store, c.fake = store, fake
        yield c
    main.state.clear()


def _session(c):
    r = c.post("/playground/sessions", json={"title": "Miniaturas"})
    assert r.status_code == 200, r.text
    return r.json()["sid"]


def test_sessions_live_in_the_person_branch(api):
    sid = _session(api)
    assert ("playground-ana", f"silver/_playground/{sid}/session.json") in api.store.objs
    assert [s["title"] for s in api.get("/playground/sessions").json()] == ["Miniaturas"]
    assert api.get("/playground/sessions", headers={"x-studio-user": "Luis"}).json() == []   # cada uno la suya
    assert api.post("/playground/sessions", json={"title": "x"}, headers={"x-studio-user": ""}).status_code == 401


def test_run_only_with_approved_templates_and_one_job_per_seed(api):
    sid = _session(api)
    bad = api.post(f"/playground/sessions/{sid}/runs", json={"template": "no-existe", "params": {}})
    assert bad.status_code == 422
    extra = api.post(f"/playground/sessions/{sid}/runs", json={"template": "txt2img_basic",
                                                                "params": {"prompt": "x", "hack": 1}})
    assert extra.status_code == 422
    r = api.post(f"/playground/sessions/{sid}/runs", json={"template": "txt2img_basic",
                                                            "params": {"prompt": "una montaña"}, "seeds": [1, 2, 3]})
    assert r.status_code == 200, r.text
    assert [j.params["params"]["seed"] for j in api.fake.jobs] == [1, 2, 3]
    assert {j.branch for j in api.fake.jobs} == {"playground-ana"} and api.fake.jobs[0].capability == "gen.image"
    detail = api.get(f"/playground/sessions/{sid}").json()
    assert detail["runs"][0]["job_views"][0]["status"] == "COMPLETED"


def test_paid_provider_needs_confirmation(api, monkeypatch):
    from studio.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "runpod_enabled", True)
    monkeypatch.setattr(s, "runpod_endpoint_image", "ep")
    sid = _session(api)
    body = {"template": "txt2img_basic", "params": {"prompt": "x"}, "provider": "runpod-serverless"}
    assert "factura" in api.post(f"/playground/sessions/{sid}/runs", json=body).json()["detail"]
    assert api.post(f"/playground/sessions/{sid}/runs", json={**body, "confirm_paid": True}).status_code == 200


def test_brand_style_is_prefixed_to_the_prompt(api):
    from test_brand import _kit

    from studio.brand.library import register_kit
    register_kit(_kit(generation={"prompt_prefix": "neón cian, noche", "negative_prompt": "texto"}),
                 api.store, by="Ana")
    sid = _session(api)
    r = api.post(f"/playground/sessions/{sid}/runs", json={"template": "txt2img_basic", "brand": "acme",
                                                            "params": {"prompt": "una montaña"}})
    assert r.json()["brand"] == "acme@1"
    p = api.fake.jobs[-1].params["params"]
    assert p["prompt"] == "neón cian, noche, una montaña" and p["negative"] == "texto"


def test_mockup_spec_comes_from_platforms_yaml(api):
    m = api.get("/platforms/instagram_reels/mockup").json()
    sz = platforms()["instagram_reels"]["safe_zone"]          # en la referencia 1080: se escala a 1440
    zones = {z["id"]: z for z in m["zones"]}
    assert (m["width"], m["height"]) == (1440, 2560)
    k = 1440 / 1080
    assert zones["top"]["h"] == round(sz["top_px"] * k) and zones["bottom"]["y"] == 2560 - round(sz["bottom_px"] * k)
    assert zones["right"]["w"] == round(sz["right_px"] * k)
    assert api.get("/platforms/myspace/mockup").status_code == 404


def test_promote_copies_only_to_campaign_silver(api):
    sid = _session(api)
    run = api.post(f"/playground/sessions/{sid}/runs", json={"template": "txt2img_basic",
                                                              "params": {"prompt": "x"}}).json()
    out = f"silver/_playground/{sid}/genai/job-1/img.png"
    api.store.objs[("playground-ana", out)] = b"png"
    url = f"/playground/sessions/{sid}/runs/{run['run_id']}/promote"
    assert api.post(url, json={"campaign_id": "cmp-9", "video_id": "v1", "paths": [out]}).status_code == 404
    assert api.post(url, json={"campaign_id": "cmp-1", "video_id": "v9", "paths": [out]}).status_code == 422
    assert api.post(url, json={"campaign_id": "cmp-1", "video_id": "v1",
                               "paths": ["bronze/x.mov"]}).status_code == 422
    r = api.post(url, json={"campaign_id": "cmp-1", "video_id": "v1", "paths": [out]})
    assert r.status_code == 200, r.text
    dest = r.json()["promoted"][0]
    assert dest["branch"] == "campaign-cmp-1" and dest["path"].startswith("silver/cmp-1/v1/playground/")
    assert dest["meta"]["from_branch"] == "playground-ana"
    assert not any(b == "main" or p.startswith("bronze/") for b, p in api.store.objs if "playground" in p)
