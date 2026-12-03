"""API de revisión con un Studio falso (sin Temporal)."""

import pytest
from fastapi.testclient import TestClient

from studio.api import main
from studio.models import GateInfo, GateKind
from studio.orchestrator.client import Studio


class FakeStudio:
    def __init__(self) -> None:
        self.submitted: list = []
        self.decisions: list = []
        self.gate_map = {
            "cmp-1:creative-plan:r1": GateInfo(id="cmp-1:creative-plan:r1", kind=GateKind.CREATIVE_PLAN,
                                               title="Plan creativo", campaign_id="cmp-1",
                                               payload={"plan": {"concept": "c"}}),
            "cmp-1--v1--d1:edit:0": GateInfo(id="cmp-1--v1--d1:edit:0", kind=GateKind.TASK, title="picture lock",
                                             campaign_id="cmp-1", review_in="kitsu", kitsu_url="http://k/1"),
            "cmp-1:creative-plan:r0": GateInfo(id="cmp-1:creative-plan:r0", kind=GateKind.CREATIVE_PLAN,
                                               title="Plan creativo", campaign_id="cmp-1", status="rejected",
                                               decided_by="Ana", notes="más épico"),
        }

    async def list_campaigns(self, limit=50, running_only=False):
        return [{"campaign_id": "cmp-1", "title": "Vlog", "videos": 2, "stage": "creative_plan",
                 "pending_gates": 1, "cost_usd": 0.4}]

    async def submit(self, brief):
        self.submitted.append(brief)
        return "cmp-new"

    async def gate(self, gate_id):
        g = self.gate_map.get(gate_id)
        if g is None:
            return None
        hist = [x.model_dump(include={"id", "status", "decided_by", "notes"}) for x in self.gate_map.values()
                if x.series == g.series and x.id != g.id and x.status != "pending"]
        return {**g.model_dump(mode="json"), "history": hist}

    async def gates(self, campaign_id):
        return [g for g in self.gate_map.values() if g.campaign_id == campaign_id]

    async def list_jobs(self, limit=50, campaign_id=""):
        return [{"job": "job-1", "status": "RUNNING", "capability": "gen.video", "campaign_id": "cmp-1"}]

    async def get_job(self, job_wid, wait_s=0):
        return {"job": job_wid, "status": "COMPLETED", "result": {"outputs": [
            {"layer": "silver", "path": "silver/p/a/x.json", "kind": "json"}]}}

    async def approve(self, gate_id, approved, notes, by, action=""):
        self.decisions.append((gate_id, approved, notes, by))

    decide = Studio.decide   # las comprobaciones reales, sobre este gate()/approve() falsos


@pytest.fixture
def client():
    fake = FakeStudio()
    main.state["studio"] = fake
    with TestClient(main.app) as c:
        c.fake = fake
        yield c
    main.state.clear()


def test_list_campaigns(client):
    assert client.get("/campaigns").json()[0]["title"] == "Vlog"


def test_submit_brief_with_videos(client):
    r = client.post("/campaigns", json={"title": "Vlog", "objective": "o", "platforms": ["tiktok"], "videos": [
        {"title": "Ep 1", "topic": "Elegir zapatilla"},
        {"title": "Ep 2", "topic": "Primer trail", "platforms": ["youtube_shorts"]}]})
    assert r.status_code == 200 and r.json() == {"campaign_id": "cmp-new"}
    b = client.fake.submitted[0]
    assert [v.topic for v in b.effective_videos()] == ["Elegir zapatilla", "Primer trail"]


def test_submit_brief_with_treatments(client):
    vid = {"title": "Ep 1", "topic": "t", "treatments": {"edit": "keep_edit", "captions": True, "intensity": "light"}}
    r = client.post("/campaigns", json={"title": "x", "objective": "o", "videos": [vid]})
    assert r.status_code == 422 and "Mantener mi montaje" in r.text           # sin vídeo subido
    vid["source_assets"] = [{"layer": "bronze", "path": "bronze/p/2026-11-25/movil/a.mp4", "kind": "video"}]
    assert client.post("/campaigns", json={"title": "x", "objective": "o", "videos": [vid]}).status_code == 200
    t = client.fake.submitted[-1].videos[0].treatments
    assert (t.edit, t.captions, t.intensity) == ("keep_edit", True, "light")


def test_submit_validates_generation_providers(client, monkeypatch):
    from studio.config import get_settings
    monkeypatch.setattr(get_settings(), "higgsfield_enabled", False)
    base = {"title": "x", "objective": "o"}
    r = client.post("/campaigns", json={**base, "generation_providers": {"gen.video": "midjourney"}})
    assert r.status_code == 422 and "midjourney" in r.json()["detail"]
    r = client.post("/campaigns", json={**base, "generation_providers": {"gen.video": "higgsfield"}})
    assert r.status_code == 422 and "no está configurado" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "higgsfield_enabled", True)   # indicador del ConfigMap, sin claves
    r = client.post("/campaigns", json={**base, "generation_providers": {"gen.video": "higgsfield"}})
    assert r.status_code == 200


def test_submit_rejects_unknown_platform(client):
    r = client.post("/campaigns", json={"title": "x", "objective": "o", "videos": [
        {"title": "Ep 1", "topic": "t", "platforms": ["myspace"]}]})
    assert r.status_code == 422 and "myspace" in r.json()["detail"]


def test_gate_detail_with_history(client):
    g = client.get("/gates/cmp-1:creative-plan:r1").json()
    assert g["payload"]["plan"]["concept"] == "c"
    assert g["history"] == [{"id": "cmp-1:creative-plan:r0", "status": "rejected", "decided_by": "Ana",
                             "notes": "más épico"}]
    assert client.get("/gates/nope:x:0").status_code == 404


def test_reject_needs_notes(client):
    r = client.post("/gates/cmp-1:creative-plan:r1", json={"approved": False, "notes": "  "})
    assert r.status_code == 422 and not client.fake.decisions


def test_decide_uses_reviewer_header(client):
    r = client.post("/gates/cmp-1:creative-plan:r1", json={"approved": True}, headers={"X-Studio-User": "ana"})
    assert r.status_code == 200
    assert client.fake.decisions == [("cmp-1:creative-plan:r1", True, "", "ana")]


def test_kitsu_and_resolved_gates_cannot_be_decided_here(client):
    assert client.post("/gates/cmp-1--v1--d1:edit:0", json={"approved": True}).status_code == 409
    assert client.post("/gates/cmp-1:creative-plan:r0", json={"approved": True}).status_code == 409


def test_platforms_and_links(client):
    ids = [p["id"] for p in client.get("/platforms").json()]
    assert "tiktok" in ids and "youtube_shorts" in ids
    assert set(client.get("/links").json()) == {"temporal", "lakefs", "langfuse", "kitsu", "api_docs", "comfyui"}


def test_assets_only_lake_layers(client):
    assert client.get("/assets", params={"prefix": "secrets/"}).status_code == 400
    assert client.get("/assets", params={"prefix": "silver/../x"}).status_code == 400
    assert client.get("/assets", params={"prefix": "silver/", "branch": "dev"}).status_code == 400


def test_inbox_lists_pending_gates_of_all_campaigns(client):
    rows = client.get("/gates").json()
    assert {g["id"] for g in rows} == {"cmp-1:creative-plan:r1", "cmp-1--v1--d1:edit:0"}
    assert all("payload" not in g and g["campaign_title"] == "Vlog" for g in rows)
    assert len(client.get("/gates", params={"status": "all"}).json()) == 3


def test_catalog_endpoints(client):
    caps = client.get("/capabilities").json()
    assert caps["gen.video"]["default_provider"] == "comfy-local"
    assert caps["gen.video"]["providers"]["comfy-local"]["available"] is True
    t = client.get("/templates").json()
    assert "txt2img_basic" in t["generation"] and "a-b-c-explainer" in t["overlay"]
    kit = client.get("/brand-kits").json()[0]
    assert kit["id"] == "colombianizando" and "files" not in kit["fonts"]
    ag = {a["name"]: a for a in client.get("/agents").json()}
    assert ag["story-editor"]["queue"] == "studio-agents" and "medallion" in ag["story-editor"]["mcp"]


def test_jobs(client):
    assert client.get("/jobs").json()[0]["capability"] == "gen.video"
    assert client.get("/jobs/job-1").json()["status"] == "COMPLETED"


def test_presigned_url_uses_public_endpoint():
    """El navegador no resuelve el host interno del clúster: la URL firmada va contra el endpoint público."""
    from studio.config import Settings
    from studio.medallion.store import MediaStore
    from studio.models import AssetRef, Layer

    ref = AssetRef(layer=Layer.SILVER, path="silver/x/a.wav", branch="main", kind="audio")
    internal = MediaStore(Settings(lakefs_endpoint="http://lakefs:8000"))
    assert internal.presigned_url(ref).startswith("http://lakefs:8000/media/main/silver/x/a.wav")
    public = MediaStore(Settings(lakefs_endpoint="http://lakefs:8000", lakefs_public_endpoint="http://localhost:8000/"))
    url = public.presigned_url(ref)
    assert url.startswith("http://localhost:8000/media/main/silver/x/a.wav")
    assert "X-Amz-Signature=" in url and "AWSAccessKeyId=" not in url   # SigV4: lakeFS rechaza SigV2


def test_gate_actions_only_on_failure_gates(client):
    # retry/skip/abort solo valen en gates de fallo; una acción desconocida se rechaza antes de tocar Temporal
    r = client.post("/gates/cmp-1:creative-plan:r1", json={"approved": True, "action": "skip"},
                    headers={"X-Studio-User": "ana"})
    assert r.status_code == 422 and "gates de fallo" in r.json()["detail"]
    r = client.post("/gates/cmp-1:creative-plan:r1", json={"approved": True, "action": "bailar"},
                    headers={"X-Studio-User": "ana"})
    assert r.status_code == 422 and not client.fake.decisions


def test_campaign_control_needs_a_user_and_a_known_action(client):
    assert client.post("/campaigns/cmp-1/pause", json={}).status_code == 401
    assert client.post("/campaigns/cmp-1/bailar", json={}, headers={"X-Studio-User": "ana"}).status_code == 404


def test_assets_hide_sidecars_and_internal_libraries(client, monkeypatch):
    from studio.medallion import store as store_mod

    paths = ["bronze/x/2026-11-20/movil/a.mp4", "bronze/x/2026-11-20/movil/a.mp4.probe.json",
             "bronze/_voices/ana/v1/reference.wav", "bronze/_brand/k/v1/brand.yaml"]

    class Lake:
        def list(self, prefix, branch, limit=1000):
            return [p for p in paths if p.startswith(prefix)]

    monkeypatch.setattr(store_mod, "MediaStore", Lake)
    assert [a["path"] for a in client.get("/assets").json()] == ["bronze/x/2026-11-20/movil/a.mp4"]
    assert [a["path"] for a in client.get("/assets", params={"prefix": "bronze/_voices/"}).json()] == [
        "bronze/_voices/ana/v1/reference.wav"]



def test_assets_previews_bring_signed_urls_for_video_and_images(client, monkeypatch):
    """El asistente «Crear vídeo» elige material con miniaturas: solo vídeo e imagen, con URL firmada."""
    from studio.api import deps
    from studio.medallion import store as store_mod

    paths = ["bronze/x/d/movil/a.mp4", "bronze/x/d/movil/b.jpg", "bronze/x/d/movil/c.wav"]

    class Lake:
        def list(self, prefix, branch, limit=1000):
            return [p for p in paths if p.startswith(prefix)]

        def presigned_url(self, ref, expires_s=3600):
            return f"http://lake/{ref.path}"
    monkeypatch.setattr(store_mod, "MediaStore", Lake)
    monkeypatch.setattr(deps, "store", lambda: Lake())
    rows = client.get("/assets", params={"previews": "true"}).json()
    assert [(r["path"], r["url"]) for r in rows] == [("bronze/x/d/movil/a.mp4", "http://lake/bronze/x/d/movil/a.mp4"),
                                                     ("bronze/x/d/movil/b.jpg", "http://lake/bronze/x/d/movil/b.jpg")]
    assert all("url" not in r for r in client.get("/assets").json())        # sin el parámetro, como siempre


def test_final_pieces_pick_latest_master_captions_and_copy():
    """La página de campaña enseña lo que se publica: el master más reciente, sus subtítulos y el copy."""
    from studio.api.main import _final_pieces

    base = "silver/c/v/d/"
    outs = [{"path": base + p, "layer": "silver", "kind": "video"} for p in (
        "master_v1.mp4", "master_v3.mp4", "master_v2.mp4", "gfx/overlay_v3.mov", "gfx/captions_v1.srt",
        "gfx/captions_v2.srt", "copy_v1.json", "color/look_v3.json", "finish/conform_v2.mp4")]
    f = _final_pieces(outs)
    assert f["master"]["path"].endswith("master_v3.mp4")
    assert f["captions"]["path"].endswith("captions_v2.srt")
    assert f["copy"]["path"].endswith("copy_v1.json")
    assert _final_pieces([])["master"] is None



def test_services_describe_each_service_and_where_material_lives(client):
    d = client.get("/services").json()
    ids = {x["id"] for x in d["services"]}
    assert {"api", "temporal", "lakefs", "s3", "postgres", "comfyui"} <= ids
    assert all(x["purpose"] for x in d["services"])
    st = d["storage"]
    assert st["repo"] and st["bucket"] and [layer["layer"] for layer in st["layers"]] == ["bronze", "silver", "gold"]
    assert all(layer["url"].startswith(st["lakefs_url"]) for layer in st["layers"])


def test_publish_package_exposes_each_variant_as_a_lake_file(tmp_path):
    """La web pinta el paquete de publicación: cada variante fabricada lleva su fichero (para firmar la URL);
    sin paquete (campañas anteriores a la fase 5) no hay nada."""
    import json as _json

    from studio.api.main import _publish_package

    pkg = {"recommended": "2k", "variants": [{"id": "2k", "path": "silver/c/v/d/master_v1.mp4"},
                                             {"id": "archivo-4k", "path": "", "skipped": "base 1080"}]}

    class Lake:
        def get_file(self, ref, dest):
            dest.write_text(_json.dumps(pkg))
            return dest

    outs = [{"layer": "silver", "path": "silver/c/v/d/publish/publish.json", "branch": "campaign-c"}]
    got = _publish_package(Lake(), outs)
    assert got["variants"][0]["file"] == {"layer": "silver", "path": "silver/c/v/d/master_v1.mp4",
                                          "branch": "campaign-c", "kind": "video"}
    assert "file" not in got["variants"][1]
    assert _publish_package(Lake(), []) is None


def test_references_upload_list_detail_and_compare(client, monkeypatch):
    import json as _json
    from pathlib import Path

    from studio.medallion import store as store_mod
    from studio.orchestrator import references as refs

    files: dict[str, bytes] = {}
    started = []

    class Lake:
        def list(self, prefix, branch, limit=1000):
            return [p for p in files if p.startswith(prefix)]

        def exists(self, path, branch):
            return path in files

        def put_file(self, local, path, branch, kind="video", meta=None):
            files[path] = Path(local).read_bytes()

        def put_json(self, data, path, branch):
            files[path] = _json.dumps(data).encode()

        def get_file(self, ref, dest):
            dest.write_bytes(files[ref.path])
            return dest

        def commit(self, *a, **k):
            return "c"

        def presigned_url(self, ref, expires_s=3600):
            return f"http://lake/{ref.path}"

    async def start(ref_id, video_path, **kw):
        started.append((ref_id, video_path))
        return f"reference-{ref_id}"

    async def status(ref_id):
        return None
    monkeypatch.setattr(store_mod, "MediaStore", Lake)
    monkeypatch.setattr(refs, "start_reference", start)
    monkeypatch.setattr(refs, "reference_status", status)
    mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64
    h = {"X-Studio-User": "ana"}
    assert client.post("/references", files={"file": ("reel.mp4", mp4)}, data={"name": "x"}).status_code == 401
    r = client.post("/references", files={"file": ("reel.mp4", mp4)}, data={"name": "Creador Tech", "note": "ritmo"},
                    headers=h).json()
    assert "ref_id" in r, r
    assert r["ref_id"].startswith("creador-tech-") and started == [(r["ref_id"], r["video"])]
    ref = r["ref_id"]
    lst = client.get("/references").json()
    assert [x["ref_id"] for x in lst] == [ref] and lst[0]["analyzed"] is False
    style = {"ref_id": ref, "measured": {"rhythm": {"asl_s": 1.5}, "color": {"palette": [{"hex": "#111111"}]}},
             "interpreted": {"summary": "rápido", "tone": "hype", "energy": "high"}}
    files[f"silver/_references/{ref}/style.json"] = _json.dumps(style).encode()
    files[f"silver/_references/{ref}/STYLE.md"] = b"# Estilo"
    files[f"silver/_references/{ref}/sheets/sheet_01.jpg"] = b"jpg"
    d = client.get(f"/references/{ref}").json()
    assert d["analyzed"] and d["asl_s"] == 1.5 and d["style_md"] == "# Estilo"
    assert d["sheets"][0]["url"].endswith("sheet_01.jpg") and d["palette"] == ["#111111"]
    assert client.get("/references/no-existe").status_code == 404
    bad = client.post("/references/compare", json={"ref_ids": [ref, "otra-1"], "title": "Tech"}, headers=h)
    assert bad.status_code == 422 and "al menos 2" in bad.json()["detail"]
    assert d["name"] == "Creador Tech" and d["video_asset"]["url"].endswith(".mp4")
    # solo medido (sin lectura de diseño): la ficha sale igual, con interpreted None
    del files[f"silver/_references/{ref}/style.json"], files[f"silver/_references/{ref}/STYLE.md"]
    files[f"silver/_references/{ref}/measures.json"] = _json.dumps({"rhythm": {"asl_s": 2.0}}).encode()
    d = client.get(f"/references/{ref}").json()
    assert d["measured"] and not d["analyzed"] and d["style"]["interpreted"] is None
    assert "Solo lo medido" in d["style_md"]
    # renombrar y archivar: sale de la lista y entra en la de archivadas
    r = client.patch(f"/references/{ref}", json={"name": "Creador X", "archived": True}, headers=h).json()
    assert r["name"] == "Creador X" and r["archived"]
    assert client.get("/references").json() == []
    assert [x["name"] for x in client.get("/references?archived=true").json()] == ["Creador X"]
    assert client.patch("/references/no-existe", json={"archived": True}, headers=h).status_code == 404
    files["silver/_benchmarks/tech/benchmark.json"] = _json.dumps({"title": "Tech", "metrics": []}).encode()
    assert client.get("/references/benchmarks").json()[0]["path"] == "silver/_benchmarks/tech"


def test_listing_a_branch_that_does_not_exist_yet_is_empty():
    """El playground de alguien que nunca lo ha usado: su rama no existe y el lago rechaza el listado (400)."""
    from botocore.exceptions import ClientError

    from studio.config import Settings
    from studio.medallion.store import MediaStore

    s = MediaStore(Settings(lakefs_endpoint="http://lakefs:8000"))
    bad = ClientError({"Error": {"Code": "BadRequest", "Message": "400"}}, "ListObjectsV2")

    def boom(**kw):
        raise bad
    s._s3.list_objects_v2 = boom
    status = {"code": 404}
    s._api = type("Api", (), {"get": lambda self, url: type("R", (), {"status_code": status["code"]})()})()
    assert s.list("playground/", "playground-persona-nueva") == []
    status["code"] = 200                                        # la rama existe: el error es real y se propaga
    with pytest.raises(ClientError):
        s.list("playground/", "playground-ana")
