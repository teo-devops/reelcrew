"""Estudio de voz: subidas, rejilla A/B, revocación, versiones y rutas de la API (sin lakeFS ni Temporal)."""

import io

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from test_voice import _MemStore

from studio.api import deps, main
from studio.api.uploads import received, sniff
from studio.voice.jobs import check_overrides, tts_job
from studio.voice.library import VoiceProfile, load_voice, new_version, register_voice, revoke, versions
from studio.voice.takes import MAX_TAKES, expand, playground_branch

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt "
PDF = b"%PDF-1.7\n"


def _upload(data: bytes, name: str) -> UploadFile:
    return UploadFile(io.BytesIO(data), filename=name)


# ------------------------------------------------------------------ subidas
def test_sniff_by_content_not_extension():
    assert sniff(WAV) == "wav" and sniff(PDF) == "pdf" and sniff(b"\x89PNG\r\n\x1a\nxx") == "png"
    assert sniff(b"wOF2....") == "woff2" and sniff(b'  {"a": 1}') == "json" and sniff(b"hola") == ""


def test_upload_rejects_wrong_type_size_and_svg_scripts():
    with pytest.raises(HTTPException) as e, received(_upload(PDF, "voz.wav"), "audio"):
        pass
    assert e.value.status_code == 415                 # la extensión no engaña
    with received(_upload(WAV, "../../etc/voz final.wav"), "audio") as r:
        assert r.type == "wav" and r.name == "voz-final.wav" and r.path.exists()
    assert not r.path.exists()                        # el temporal se borra al salir
    evil = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    with pytest.raises(HTTPException) as e, received(_upload(evil, "logo.svg"), "image"):
        pass
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e, received(_upload(b"", "vacio.wav"), "audio"):
        pass
    assert e.value.status_code == 422


# ------------------------------------------------------------------ laboratorio
def test_grid_expands_per_seed_and_is_bounded():
    takes = expand({"exaggeration": [0.4, 0.7], "cfg_weight": [0.3, 0.5]}, [1, 2])
    assert len(takes) == 8 and takes[0] == (1, {"cfg_weight": 0.3, "exaggeration": 0.4})
    assert expand({}, [7]) == [(7, {})]
    with pytest.raises(ValueError, match="máximo"):
        expand({"temperature": [0.5, 0.6, 0.7, 0.8, 0.9]}, [1, 2, 3])
    assert MAX_TAKES == 12


def test_overrides_are_bounded_and_reach_the_job():
    with pytest.raises(ValueError):
        check_overrides({"steps": 10})
    with pytest.raises(ValueError):
        check_overrides({"cfg_weight": 3})
    p = VoiceProfile(voice_id="ana", owner="Ana")
    job = tts_job(p, "Hola.", video_id="b1", index=1, function="hook", seed=9, overrides={"exaggeration": 0.9},
                  filename_prefix="b1_t01")
    assert job["params"]["exaggeration"] == 0.9 and job["params"]["cfg_weight"] == 0.4      # resto del preset
    assert job["params"]["seed"] == 9 and job["params"]["filename_prefix"] == "b1_t01"


def test_playground_branch_is_per_person():
    assert playground_branch("Ana López") == "playground-ana-l-pez"
    with pytest.raises(ValueError):
        playground_branch("  ")


# ------------------------------------------------------------------ biblioteca: versiones y revocación
def _voice(tmp_path, store):
    ref, consent = tmp_path / "r.wav", tmp_path / "c.pdf"
    ref.write_bytes(WAV)
    consent.write_bytes(PDF)
    return register_voice(VoiceProfile(voice_id="ana", owner="Ana", lexicon={"GPU": "ge pe u"}), ref, consent, store)


def test_new_version_copies_reference_and_consent(tmp_path):
    store = _MemStore()
    _voice(tmp_path, store)
    v2 = new_version("ana", by="Luis", presets={"hook": {"exaggeration": 0.8}}, store=store)
    assert v2.version == 2 and v2.lexicon == {"GPU": "ge pe u"}
    assert load_voice("ana", store).preset("hook")["exaggeration"] == 0.8
    assert store.objs[("main", "bronze/_voices/ana/v2/reference.wav")] == WAV
    assert ("main", "bronze/_voices/ana/v2/consent.pdf") in store.objs
    with pytest.raises(ValueError):
        new_version("ana", by="Luis", presets={"hook": {"steps": 1}}, store=store)


def test_revoked_voice_cannot_be_used(tmp_path):
    store = _MemStore()
    _voice(tmp_path, store)
    with pytest.raises(ValueError):
        revoke("ana", "Ana", "  ", store)
    revoke("ana", "Ana", "retira el permiso", store)
    with pytest.raises(PermissionError, match="revocada"):
        load_voice("ana", store)
    with pytest.raises(FileExistsError):
        revoke("ana", "Ana", "otra vez", store)
    assert versions(store, "ana") == [1]              # nada se borra


# ------------------------------------------------------------------ API
class _Studio:
    def __init__(self):
        self.batches = []

    async def start_voice_batch(self, inp):
        self.batches.append(inp)
        return f"vbatch-{inp.voice_id}-{inp.batch_id}"


@pytest.fixture
def api(tmp_path, monkeypatch):
    store = _MemStore()
    store.s = type("S", (), {"lakefs_main_branch": "main"})()
    store.ensure_branch = lambda branch, source=None: None
    store.merge = lambda source, dest=None, message="": ""
    store.put_json = lambda data, path, branch: store.objs.__setitem__((branch, path), b"{}")
    monkeypatch.setattr(deps, "store", lambda: store)
    from studio.api.routers import voices
    monkeypatch.setattr(voices, "store", lambda: store)
    fake = _Studio()
    main.state["studio"] = fake
    with TestClient(main.app) as c:
        c.store, c.fake = store, fake
        yield c
    main.state.clear()


def _create(c, **over):
    consent = over.pop("consent", True)
    data = {"voice_id": "ana", "owner": "Ana", "display_name": "Ana", **over}
    files = {"reference": ("ref.wav", WAV, "audio/wav")}
    if consent:
        files["consent"] = ("c.pdf", PDF, "application/pdf")
    return c.post("/voices", data=data, files=files, headers={"x-studio-user": "Luis"})


def test_create_voice_needs_user_but_not_consent(api):
    files = {"reference": ("ref.wav", WAV, "audio/wav")}
    assert api.post("/voices", data={"voice_id": "ana"}, files=files).status_code == 401
    assert _create(api, accent="xx-YY").status_code == 422
    r = _create(api, consent=False)                                   # ADR-0008: documento opcional
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 1 and r.json()["warnings"]          # WAV de prueba: avisa, no bloquea
    assert _create(api).status_code == 409                            # ya existe: versión nueva desde la ficha


def test_batch_is_launched_on_the_person_playground(api):
    assert _create(api).status_code == 200
    r = api.post("/voices/ana/batches", json={"text": "Hola GPU.", "function": "hook", "seeds": [1, 2],
                                             "grid": {"exaggeration": [0.5, 0.8]}},
                 headers={"x-studio-user": "Luis"})
    assert r.status_code == 200, r.text
    inp = api.fake.batches[0]
    assert len(inp.takes) == 4 and inp.branch == "playground-luis"
    assert "ge pe u" in inp.takes[0].tts["params"]["text"]           # léxico aplicado
    assert inp.takes[0].tts["input_assets"]["reference_audio"] == "bronze/_voices/ana/v1/reference.wav"
    too_many = {"text": "x", "seeds": list(range(13))}
    assert api.post("/voices/ana/batches", json=too_many, headers={"x-studio-user": "Luis"}).status_code == 422
