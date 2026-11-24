"""Brand kits: modelo, contraste, DTCG (ida y vuelta, alias, Tokens Studio), Figma, CSS, librería versionada,
descargas a prueba de SSRF y el kit fijado en la campaña."""

import socket

import httpx
import pytest
from fastapi.testclient import TestClient
from test_voice import _MemStore

from studio.brand import dtcg, fetch, figma
from studio.brand.css import brand_css
from studio.brand.library import load_kit, register_kit, seed_kit, versions
from studio.brand.model import BrandKit
from studio.brand.validate import check, contrast
from studio.gfx.brand import load_brand, parse_ref

FONTS = {"display": "Inter Black", "heading": "Inter", "body": "Inter", "mono": "JetBrains Mono"}


def _kit(**over) -> BrandKit:
    colors = {"accent_tech": "#2EE6FF", "accent_local": "#FFD43B", "text": "#F5F7FA", "muted": "#8F9BB3",
              "ink": "#080D17", "card": "#121A2B", "ok": "#3DDC97", "error": "#FF5C5F"}
    return BrandKit(**{"id": "acme", "name": "Acme", "colors": colors, "fonts": FONTS, **over})


# ------------------------------------------------------------------ modelo y contraste
def test_kit_requires_roles_and_valid_hex():
    with pytest.raises(ValueError, match="Faltan roles"):
        BrandKit(id="x1", name="x", colors={"text": "#fff"}, fonts=FONTS)
    with pytest.raises(ValueError, match="hexadecimal"):
        _kit(colors={**_kit().colors, "text": "blanco"})
    assert _kit(colors={**_kit().colors, "text": "#fff"}).colors["text"] == "#FFFFFF"


def test_contrast_and_colorblind_checks():
    assert contrast("#000000", "#FFFFFF") == 21.0
    assert check(_kit())["warnings"] == []
    bad = check(_kit(colors={**_kit().colors, "muted": "#1A2233", "ok": "#7F7F00", "error": "#807A00"}))
    assert any("muted sobre card" in w for w in bad["warnings"])
    assert any("daltonismo" in w or "ok y error" in w for w in bad["warnings"])


def test_seed_kit_is_version_zero_and_render_dict_is_backwards_compatible():
    kit = seed_kit("colombianizando")
    assert kit.version == 0 and kit.source.type == "seed" and "files" not in kit.fonts
    brand = load_brand("colombianizando")
    assert brand["colors"]["accent_tech"] == "#2EE6FF" and brand["overlay"]["face_zone"] == [545, 1345]
    assert parse_ref("acme@3") == ("acme", 3) and parse_ref({"id": "acme", "version": 2}) == ("acme", 2)


# ------------------------------------------------------------------ DTCG
def test_dtcg_round_trip():
    kit = _kit(motion={"enter_ms": 180, "overshoot": 1.25}, overlay={"face_zone": [500, 1300]})
    back = dtcg.from_dtcg(dtcg.to_dtcg(kit))
    assert back["missing"] == []
    assert back["kit"]["colors"]["accent_tech"] == "#2EE6FF" and back["kit"]["fonts"]["mono"] == "JetBrains Mono"
    assert back["kit"]["motion"] == {"enter_ms": 180, "overshoot": 1.25}
    assert back["kit"]["overlay"] == {"face_zone": [500, 1300]}


def test_dtcg_aliases_synonyms_and_unmapped():
    doc = {
        "palette": {"$type": "color", "blue": {"500": {"$value": "#3366FF"}}, "black": {"$value": "#000000"}},
        "semantic": {"$type": "color", "primary": {"$value": "{palette.blue.500}"},
                     "background": {"$value": "{palette.black}"},
                     "success": {"$value": {"colorSpace": "srgb", "components": [0, 1, 0]}}},
        "typography": {"$type": "fontFamily", "heading": {"$value": ["Poppins", "sans-serif"]}},
    }
    res = dtcg.from_dtcg(doc)
    assert res["kit"]["colors"]["accent_tech"] == "#3366FF"         # primary -> accent_tech (alias resuelto)
    assert res["kit"]["colors"]["ink"] == "#000000" and res["kit"]["colors"]["ok"] == "#00FF00"
    assert res["kit"]["fonts"]["heading"] == "Poppins"
    assert "text" in res["missing"] and "body" in res["missing"]
    fixed = dtcg.from_dtcg(doc, {"text": "palette.blue.500"})
    assert fixed["kit"]["colors"]["text"] == "#3366FF"
    with pytest.raises(ValueError, match="Alias"):
        dtcg.flatten({"a": {"$type": "color", "$value": "{b}"}})


def test_tokens_studio_format():
    doc = {"global": {"primary": {"value": "#123456", "type": "color"}, "error": {"value": "#FF0000", "type": "color"}}}
    res = dtcg.from_dtcg(doc)
    assert res["kit"]["colors"]["accent_tech"] == "#123456" and res["kit"]["colors"]["error"] == "#FF0000"


def test_figma_variables_to_dtcg():
    payload = {"meta": {
        "variableCollections": {"c1": {"defaultModeId": "m1"}},
        "variables": {
            "v1": {"name": "Brand/Primary", "resolvedType": "COLOR", "variableCollectionId": "c1",
                   "valuesByMode": {"m1": {"r": 1, "g": 0, "b": 0, "a": 1}}},
            "v2": {"name": "Brand/Accent", "resolvedType": "COLOR", "variableCollectionId": "c1",
                   "valuesByMode": {"m1": {"type": "VARIABLE_ALIAS", "id": "v1"}}},
            "v3": {"name": "Font/Body", "resolvedType": "STRING", "variableCollectionId": "c1",
                   "valuesByMode": {"m1": "Inter"}},
        }}}
    doc = figma.variables_to_dtcg(payload)
    assert doc["brand"]["primary"] == {"$type": "color", "$value": "#FF0000"}
    assert doc["brand"]["accent"]["$value"] == "#FF0000" and doc["font"]["body"]["$value"] == "Inter"
    assert figma.file_key_from("https://www.figma.com/design/AbCdEf123456/Marca?node-id=1") == "AbCdEf123456"


def test_brand_css_exposes_variables_and_fonts():
    kit = _kit(motion={"enter_ms": 180, "panel_slide_px": 90},
               font_files=[{"family": "Inter", "weight": 700, "file": "inter-700.ttf", "license": "OFL-1.1"}])
    css = brand_css(kit)
    assert "--brand-color-accent-tech: #2EE6FF;" in css and '--brand-font-mono: "JetBrains Mono", monospace;' in css
    assert "--brand-motion-enter: 180ms;" in css and "--brand-motion-panel-slide: 90px;" in css
    assert 'url("fonts/inter-700.ttf") format("truetype")' in css


# ------------------------------------------------------------------ librería versionada
def test_register_versions_and_carry_assets(tmp_path):
    store = _MemStore()
    logo = tmp_path / "logo.svg"
    logo.write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    v1 = register_kit(_kit(logos=[{"variant": "primary", "file": "logo.svg"}]), store, by="Ana",
                      assets={"logos/logo.svg": logo})
    v2 = register_kit(_kit(name="Acme 2", logos=[{"variant": "primary", "file": "logo.svg"}]), store, by="Luis")
    assert (v1.version, v2.version) == (1, 2) and versions(store, "acme") == [1, 2]
    assert ("main", "bronze/_brand/acme/v2/logos/logo.svg") in store.objs          # copiado de v1
    assert load_kit("acme", None, store).name == "Acme 2" and load_kit("acme", 1, store).name == "Acme"
    with pytest.raises(ValueError, match="Falta el fichero"):
        register_kit(_kit(logos=[{"variant": "mono", "file": "nuevo.svg"}]), store, by="Ana")


# ------------------------------------------------------------------ descargas seguras
def _resolve(mapping):
    def fake(host, port, *a, **k):
        if host not in mapping:
            raise socket.gaierror("no")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (mapping[host], port))]
    return fake


def test_check_url_blocks_private_and_non_https(monkeypatch):
    hosts = {"ok.example": "93.184.216.34", "meta.example": "169.254.169.254", "lan.example": "10.0.0.5"}
    monkeypatch.setattr(socket, "getaddrinfo", _resolve(hosts))
    assert fetch.check_url("https://ok.example/tokens.json") == ("ok.example", "93.184.216.34")
    for url in ("http://ok.example/", "https://meta.example/", "https://lan.example/", "https://127.0.0.1/",
                "https://user:pw@ok.example/"):
        with pytest.raises(fetch.FetchError):
            fetch.check_url(url)
    from studio.config import get_settings
    monkeypatch.setattr(get_settings(), "brand_import_hosts", "fonts.googleapis.com")
    with pytest.raises(fetch.FetchError, match="permitidos"):
        fetch.check_url("https://ok.example/")


def test_redirect_to_private_address_is_refused(monkeypatch):
    hosts = {"ok.example": "93.184.216.34", "evil.example": "169.254.169.254"}
    monkeypatch.setattr(socket, "getaddrinfo", _resolve(hosts))
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx.Response(302, headers={"location": "https://evil.example/latest/meta-data"})
    real = httpx.Client
    monkeypatch.setattr(fetch.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(fetch.FetchError, match="no pública"):
        fetch.safe_fetch("https://ok.example/tokens.json")
    assert seen == [("https://93.184.216.34/tokens.json", "ok.example", "ok.example")]   # IP fijada + SNI


def test_fetch_caps_size_and_type(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _resolve({"ok.example": "93.184.216.34"}))
    real = httpx.Client
    body = b"x" * 5000
    monkeypatch.setattr(fetch.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, content=body, headers={"content-type": "text/html"})), **kw))
    with pytest.raises(fetch.FetchError, match="supera"):
        fetch.safe_fetch("https://ok.example/", max_bytes=1024)
    with pytest.raises(fetch.FetchError, match="se esperaba"):
        fetch.safe_fetch("https://ok.example/", accept=("application/json",))
    assert fetch.safe_fetch("https://ok.example/").content == body


# ------------------------------------------------------------------ API y campaña
@pytest.fixture
def api(monkeypatch):
    from studio.api import main
    from studio.api.routers import brand

    store = _MemStore()
    store.s = type("S", (), {"lakefs_main_branch": "main"})()
    monkeypatch.setattr(brand, "store", lambda: store)
    monkeypatch.setattr(brand, "_store_or_none", lambda: store)

    class _Studio:
        submitted: list = []

        async def submit(self, brief):
            self.submitted.append(brief)
            return "cmp-1"
    main.state["studio"] = _Studio()
    with TestClient(main.app) as c:
        c.store, c.fake = store, main.state["studio"]
        yield c
    main.state.clear()


def _publish(c, kit_id="acme", create=True, **kit):
    body = _kit(id=kit_id).model_dump(exclude={"id", "version"}, mode="json") | kit
    import json
    return c.post(f"/brand-kits/{kit_id}/versions", data={"kit": json.dumps(body), "create": str(create).lower()},
                  headers={"x-studio-user": "Ana"})


def test_publish_list_export_and_pin(api):
    assert _publish(api).json()["version"] == 1
    assert _publish(api).status_code == 409                                   # crear dos veces
    assert _publish(api, create=False, name="Acme v2").json()["version"] == 2
    ids = {k["id"]: k for k in api.get("/brand-kits").json()}
    assert ids["acme"]["version"] == 2 and ids["colombianizando"]["version"] == 0
    detail = api.get("/brand-kits/acme?version=1").json()
    assert detail["name"] == "Acme" and detail["versions"] == [1, 2] and "contrast" in detail["checks"]
    tokens = api.get("/brand-kits/acme/tokens.json").json()
    assert tokens["color"]["accent_tech"]["$value"] == "#2EE6FF"
    assert "--brand-color-ink" in api.get("/brand-kits/acme/brand.css").text
    brief = {"title": "t", "objective": "o", "brand": "acme"}
    assert api.post("/campaigns", json=brief).status_code == 200
    assert api.fake.submitted[-1].brand_version == 2                         # fijada la última
    assert api.post("/campaigns", json={**brief, "brand": "no-existe"}).status_code == 422
    assert api.post("/campaigns", json={**brief, "brand_version": 7}).status_code == 422


def test_import_preview_from_tokens(api):
    doc = dtcg.to_dtcg(_kit())
    r = api.post("/brand-kits/import", json={"source": "dtcg", "doc": doc}, headers={"x-studio-user": "Ana"})
    assert r.status_code == 200 and r.json()["missing"] == []
    assert api.post("/brand-kits/import", json={"source": "dtcg"}, headers={"x-studio-user": "Ana"}).status_code == 422
    assert api.post("/brand-kits/import", json={"source": "dtcg", "doc": doc}).status_code == 401
