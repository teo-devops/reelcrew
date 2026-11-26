"""Voz en off (gen.voice): guion determinista, biblioteca con consentimiento, enrutado y workers con audio."""

import json
from pathlib import Path

import pytest
import yaml

from studio.config import get_settings
from studio.integrations.comfyui import render_template
from studio.integrations.templates import list_templates
from studio.models import AssetRef, Brief, CapabilityJob
from studio.platforms import choose_route
from studio.voice import jobs as vj
from studio.voice.library import VoiceProfile, load_voice, register_voice
from studio.voice.script import MAX_BLOCK_SECONDS, normalize, prepare, split_blocks


# ------------------------------------------------------------------ guion
def test_normalize_numbers_units_and_acronyms():
    assert normalize("Tiene 12GB de VRAM.") == "Tiene doce gigas de uve erre a eme."
    assert normalize("El 50% sube a 1.200 euros, un 3,5 más.") == \
        "El cincuenta por ciento sube a mil doscientos euros, un tres coma cinco más."
    assert normalize("Espera... ya.") == "Espera. ya."


def test_lexicon_wins_over_generic_spelling():
    out = normalize("Usa la GPU con Python.", {"GPU": "ge pe u", "Python": "páizon"})
    assert out == "Usa la ge pe u con páizon."


def test_blocks_cut_at_sentence_end_and_respect_max():
    sentence = "Esta frase tiene exactamente diez palabras para medir el bloque."
    blocks = split_blocks(" ".join([sentence] * 20))
    assert len(blocks) > 1
    for b in blocks:
        assert b.text.endswith(".") and b.est_seconds <= MAX_BLOCK_SECONDS
    assert [b.index for b in blocks] == list(range(1, len(blocks) + 1))


def test_short_blocks_are_merged():
    blocks = split_blocks("Hola. " + "Una frase larga de verdad que llena el bloque entero hasta arriba. " * 7,
                          max_seconds=12)
    assert all(len(b.text) >= 21 for b in blocks)
    assert blocks[0].text.startswith("Hola.")


# ------------------------------------------------------------------ plantillas y enrutado
def test_voice_templates_are_family_voice():
    t = list_templates()
    assert t["voice_tts"]["family"] == "voice" and t["voice_convert"]["family"] == "voice"
    assert t["voice_tts"]["implementations"] == ["comfyui"]


def test_voice_goes_to_own_gpu_queue(monkeypatch):
    s = get_settings()
    for k in ("runpod_api_key", "runpod_endpoint_voice", "comfyui_remote_url"):
        monkeypatch.setattr(s, k, "")
    monkeypatch.setattr(s, "runpod_enabled", False)
    r = choose_route("gen.voice", template="voice_tts")
    assert (r["provider"], r["queue"], r["paid"], r["overflow"]) == ("comfy-local", "comfy-voice", False, None)


def test_voice_overflows_to_runpod_only_with_voice_endpoint(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "runpod_enabled", True)
    monkeypatch.setattr(s, "runpod_api_key", "rp")
    monkeypatch.setattr(s, "runpod_endpoint_voice", "")
    assert choose_route("gen.voice", template="voice_tts")["overflow"] is None
    monkeypatch.setattr(s, "runpod_endpoint_voice", "ep-voice")
    assert choose_route("gen.voice", template="voice_tts")["overflow"]["provider"] == "runpod-serverless"
    from studio.integrations.runpod import endpoint_for
    assert endpoint_for("voice") == "ep-voice"


def test_render_voice_tts_graph():
    g = render_template("voice_tts", {"text": "Hola mundo.", "reference_audio": "job_1_reference_audio.wav",
                                      "seed": 7, "model": "chatterbox-multilingual-es-es"})
    assert g["2"]["inputs"]["text"] == "Hola mundo." and g["2"]["inputs"]["seed"] == 7
    assert g["1"]["inputs"]["audio"] == "job_1_reference_audio.wav"
    assert g["2"]["inputs"]["use_watermark"] is True
    with pytest.raises(ValueError):
        render_template("voice_tts", {"reference_audio": "x.wav"})       # texto obligatorio


# ------------------------------------------------------------------ jobs de voz
def _profile(**kw) -> VoiceProfile:
    return VoiceProfile(**{"voice_id": "mi-voz", "version": 2, "owner": "Persona", **kw})


def test_tts_job_uses_accent_model_video_seed_and_preset():
    p = _profile(presets={"hook": {"temperature": 0.9}})
    j = vj.tts_job(p, "Hola, esto es un hook.", video_id="vid_a", index=1, function="hook")
    assert j["template"] == "voice_tts"
    assert j["params"]["model"] == "chatterbox-multilingual-es-es"
    assert j["params"]["temperature"] == 0.9 and j["params"]["exaggeration"] == 0.7
    assert j["params"]["filename_prefix"] == "vid_a_clip_01_hook"
    assert j["input_assets"] == {"reference_audio": "bronze/_voices/mi-voz/v2/reference.wav"}
    j2 = vj.tts_job(p, "Otro bloque distinto.", video_id="vid_a", index=2, function="desarrollo")
    assert j["params"]["seed"] == j2["params"]["seed"] != vj.seed_for("vid_b")
    assert vj.tts_job(_profile(accent="en-US", language="en"), "Hello there friend.", video_id="v",
                      index=1, function="cierre")["params"]["model"] == vj.GENERAL_MODEL


def test_tts_job_rejects_long_blocks_and_unknown_function():
    with pytest.raises(ValueError):
        vj.tts_job(_profile(), "palabra " * 200, video_id="v", index=1, function="desarrollo")
    with pytest.raises(ValueError):
        vj.tts_job(_profile(), "Hola a todos.", video_id="v", index=1, function="intro")


def test_brief_voice_id_is_validated():
    assert Brief(title="t", objective="o", voice_id="mi-voz").voice_id == "mi-voz"
    with pytest.raises(ValueError):
        Brief(title="t", objective="o", voice_id="Mi Voz!")


# ------------------------------------------------------------------ biblioteca (consentimiento)
class _MemStore:
    """MediaStore en memoria: lo justo para biblioteca y workers."""

    def __init__(self) -> None:
        self.objs: dict[tuple[str, str], bytes] = {}
        self.saved: list[AssetRef] = []
        self.commits: list[str] = []

    def put_file(self, local, path, branch, kind="video", meta=None):
        self.objs[(branch, path)] = Path(local).read_bytes()
        ref = AssetRef(layer=path.split("/", 1)[0], path=path, branch=branch, kind=kind, meta=meta or {})
        self.saved.append(ref)
        return ref

    def get_file(self, ref, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.objs[(ref.branch, ref.path)])
        return dest

    def exists(self, path, branch):
        return (branch, path) in self.objs

    def list(self, prefix, branch, limit=1000):
        return [p for (b, p) in self.objs if b == branch and p.startswith(prefix)]

    def commit(self, branch, message, metadata=None):
        self.commits.append(message)
        return "c"


def test_register_and_load_voice_with_versions(tmp_path):
    store = _MemStore()
    ref, consent = tmp_path / "r.wav", tmp_path / "c.pdf"
    ref.write_bytes(b"RIFF")
    consent.write_bytes(b"%PDF")
    p1 = register_voice(VoiceProfile(voice_id="mi-voz", owner="Persona", lexicon={"GPU": "ge pe u"}),
                        ref, consent, store)
    p2 = register_voice(VoiceProfile(voice_id="mi-voz", owner="Persona"), ref, consent, store)
    assert (p1.version, p2.version) == (1, 2)
    loaded = load_voice("mi-voz", store)
    assert loaded.version == 2 and loaded.owner == "Persona"
    assert load_voice("mi-voz", store, version=1).lexicon == {"GPU": "ge pe u"}
    assert ("main", "bronze/_voices/mi-voz/v2/reference.wav") in store.objs


def test_voice_without_consent_document_is_usable(tmp_path):
    """ADR-0008: el documento de consentimiento es opcional; la voz se carga igual."""
    store = _MemStore()
    y = tmp_path / "voice.yaml"
    y.write_text(yaml.safe_dump({"accent": "en-GB", "language": "en"}))
    store.put_file(y, "bronze/_voices/otra/v1/voice.yaml", "main", "other")
    p = load_voice("otra", store)
    assert p.consent_file == "" and p.consent_path() == "" and p.language == "en"
    with pytest.raises(KeyError):
        load_voice("no-existe", store)


def test_register_and_new_version_without_consent(tmp_path):
    from studio.voice.library import VoiceProfile, new_version, register_voice

    store = _MemStore()
    ref = tmp_path / "ref.wav"
    ref.write_bytes(b"RIFF0000WAVE")
    p = register_voice(VoiceProfile(voice_id="sin-doc", accent="en-US", language="en"), ref, None, store, by="Ana")
    assert p.version == 1 and p.consent_file == ""
    assert not any(path.endswith("consent.pdf") for _, path in store.objs)
    v2 = new_version("sin-doc", by="Ana", lexicon={"GPU": "G P U"}, store=store)
    assert v2.version == 2 and v2.consent_file == "" and v2.lexicon == {"GPU": "G P U"}


def test_prepare_uses_voice_lexicon():
    blocks = prepare("La GPU tiene 8GB.", {"GPU": "ge pe u"})
    assert blocks[0].text == "La ge pe u tiene ocho gigas."


# ------------------------------------------------------------------ workers con audio
class _FakeComfy:
    def __init__(self, *a, **k) -> None:
        self.base = "http://127.0.0.1:8188"
        self.uploaded: list[str] = []
        self.graph: dict = {}

    async def upload_input(self, local):
        self.uploaded.append(local.name)
        return local.name

    async def submit(self, graph):
        self.graph = graph
        return "p1"

    async def wait(self, prompt_id):
        return {"3": {"audio": [{"filename": "vid_a_clip_01_hook_00001_.flac", "type": "output"}]}}

    async def download(self, f, dest_dir):
        dest_dir.mkdir(parents=True, exist_ok=True)
        p = dest_dir / f["filename"]
        p.write_bytes(b"fLaC")
        return p


@pytest.mark.asyncio
async def test_comfy_worker_uploads_voice_inputs_and_saves_audio(monkeypatch, tmp_path):
    from temporalio.testing import ActivityEnvironment

    from studio.edge import comfy_worker as cw

    store = _MemStore()
    ref = tmp_path / "r.wav"
    ref.write_bytes(b"RIFF")
    store.put_file(ref, "bronze/_voices/mi-voz/v1/reference.wav", "main", "audio")      # solo en main
    comfy = _FakeComfy()
    monkeypatch.setattr(cw, "MediaStore", lambda: store)
    monkeypatch.setattr(cw, "ComfyUI", lambda *a, **k: comfy)
    spec = vj.tts_job(_profile(version=1), "Hola, esto es un hook.", video_id="vid_a", index=1, function="hook")
    job = CapabilityJob(id="job_v", capability="gen.voice", provider="comfy-local", project="p",
                        branch="campaign-x", params={**spec, "asset_id": "vid_a",
                                                     "voice": {"voice_id": "mi-voz", "version": 1}})
    res = await ActivityEnvironment().run(cw.comfy_generate, job)
    assert comfy.uploaded == ["job_v_reference_audio.wav"]
    assert comfy.graph["1"]["inputs"]["audio"] == "job_v_reference_audio.wav"
    assert comfy.graph["2"]["inputs"]["text"] == "Hola, esto es un hook."
    out = res.outputs[0]
    assert res.ok and out.kind == "audio" and out.branch == "campaign-x"
    assert out.path == "silver/p/vid_a/genai/job_v/vid_a_clip_01_hook_00001_.flac"
    assert out.meta["voice"] == {"voice_id": "mi-voz", "version": 1}


@pytest.mark.asyncio
async def test_runpod_worker_sends_audio_inputs(monkeypatch, tmp_path):
    from temporalio.testing import ActivityEnvironment

    from studio.edge import cloud_gen_worker as cg

    store = _MemStore()
    for name in ("reference.wav",):
        f = tmp_path / name
        f.write_bytes(b"RIFF")
        store.put_file(f, f"bronze/_voices/mi-voz/v1/{name}", "main", "audio")
    guide = tmp_path / "guia.wav"
    guide.write_bytes(b"RIFF2")
    store.put_file(guide, "bronze/p/2026-11-21/mic/guia.wav", "campaign-x", "audio")
    sent: dict = {}

    class _RP:
        def __init__(self, endpoint):
            sent["endpoint"] = endpoint

        async def run(self, workflow, images):
            sent.update(workflow=workflow, images=[i["name"] for i in images])
            return "rid"

        async def wait(self, rid, on_poll=None):
            return {"status": "COMPLETED", "output": {}}

        async def save_outputs(self, output, dest, on_chunk=None):
            dest.mkdir(parents=True, exist_ok=True)
            p = dest / "vid_a_clip_01_hook_00001_.flac"
            p.write_bytes(b"fLaC")
            return [p]

    monkeypatch.setattr(cg, "MediaStore", lambda: store)
    monkeypatch.setattr(cg, "RunPodComfy", _RP)
    monkeypatch.setattr(cg, "endpoint_for", lambda family: f"ep-{family}")
    spec = vj.convert_job(_profile(version=1), "bronze/p/2026-11-21/mic/guia.wav", video_id="vid_a",
                          index=1, function="hook")
    job = CapabilityJob(id="job_c", capability="gen.voice", provider="runpod-serverless", project="p",
                        branch="campaign-x", params={**spec, "asset_id": "vid_a"})
    res = await ActivityEnvironment().run(cg.runpod_comfy_generate, job)
    assert sent["endpoint"] == "ep-voice"
    assert sorted(sent["images"]) == ["job_c_reference_audio.wav", "job_c_source_audio.wav"]
    assert sent["workflow"]["1"]["inputs"]["audio"] == "job_c_source_audio.wav"
    assert res.outputs[0].kind == "audio"


def test_qa_word_error_rate():
    from studio.voice.qa import wer, words

    ref = words("Hola, ¿qué tal estás?")
    assert ref == ["hola", "que", "tal", "estas"]
    assert wer(ref, ref) == 0
    assert wer(ref, ["hola", "tal", "estas"]) == pytest.approx(0.25)
    path = get_settings().repo_root / ".claude/skills/voiceover-direction/scripts/check_voiceover.py"
    assert "from studio.voice.qa import measure_take" in path.read_text()   # el script envuelve la medida
    json.dumps({"ok": True})


# ------------------------------------------------------------------ inglés (ADR-0008)
def test_english_script_normalization():
    from studio.voice.script import normalize

    assert normalize("There are 1,200 people; 50% use 3.5 GB on a GPU.", language="en") == (
        "There are one thousand two hundred people; fifty percent use three point five gigabytes on a G P U.")
    assert normalize("Launched in 2024 for $5 and £20.", language="en-GB") == (
        "Launched in twenty twenty-four for five dollars and twenty pounds.")
    # el español no cambia
    assert normalize("Hay 1.200 personas y el 50% usa 3,5 GB.") == (
        "Hay mil doscientos personas y el cincuenta por ciento usa tres coma cinco gigas.")
    with pytest.raises(ValueError):
        normalize("hola", language="fr")


def test_english_accents_use_the_general_model_and_english():
    from studio.voice.jobs import ACCENTS, MODEL_BY_ACCENT, tts_job
    from studio.voice.library import VoiceProfile

    assert ACCENTS["en-US"] == ACCENTS["en-GB"] == "en"
    p = VoiceProfile(voice_id="john-uk", accent="en-GB", language="en")
    job = tts_job(p, "Hello there, this is a test of the voice.", video_id="v1", index=1, function="hook")
    assert job["params"]["model"] == MODEL_BY_ACCENT["en-GB"] == "chatterbox"
    assert job["params"]["language"] == "en"


def test_videos_inherit_language_and_voice():
    from studio.models import Brief, VideoTopic

    b = Brief(title="t", objective="o", voice_id="ana", videos=[
        VideoTopic(title="a", topic="x"), VideoTopic(title="b", topic="y", language="en", voice_id="john-uk")])
    assert [(v.language, v.voice_id) for v in b.effective_videos()] == [("es", "ana"), ("en", "john-uk")]
    with pytest.raises(ValueError):
        VideoTopic(title="c", topic="z", language="fr")
