"""ASS como capa de grafismo (ADR-0011): lint (sobre el overlay externo real del usuario), desplazamiento,
quemado con libass en el master, subida e ingesta."""

import shutil
import subprocess
from pathlib import Path

import pytest

from studio.gfx.ass import lint, parse, plain, s2t, shift, t2s
from studio.platforms import platform_spec

FIX = Path(__file__).parent / "fixtures" / "ass" / "ejemplo_externo.ass"
ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="necesita ffmpeg")


def test_parse_and_plain_text():
    doc = parse(FIX.read_text())
    assert doc["info"]["PlayResX"] == "1440" and set(doc["styles"]) == {"G", "Sub"}
    sub = next(e for e in doc["events"] if e["style"] == "Sub")
    assert sub["start"] == pytest.approx(0.86) and plain(sub["text"]) == "BUENAS"
    assert plain(r"{\p1}m 0 0 l 10 10{\p0}") == ""                     # los dibujos no son texto
    assert s2t(t2s("0:01:15.46")) == "0:01:15.46"


def test_lint_finds_what_the_external_overlay_gets_wrong():
    r = lint(FIX.read_text(), platform_spec("instagram_reels"), base_duration=76.8,
             spoken_cta="Sígueme para más actualizaciones", fonts=frozenset({"dejavu sans", "inter"}))
    text = "\n".join(r["problems"])
    assert not r["ok"]
    assert "10 rótulos de texto en la franja inferior" in text              # subtítulos bajo la interfaz de IG
    assert "franja superior" in text and "HOMELAB" in text                 # pastillas bajo la cabecera de la app
    assert "5 rótulos de texto en la columna derecha" in text
    assert "Montserrat ExtraBold" in text                                   # fuente no instalada
    assert "SÍGUENOS PARA MÁS" in text                                      # CTA rotulado ≠ hablado
    assert any("HOME LAB / HOMELAB" in w for w in r["warnings"])
    assert r["stats"]["subtitle_style"] == "Sub"


def test_lint_passes_a_clean_overlay_and_checks_aspect_and_duration():
    ok = """[Script Info]
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, Alignment, MarginL, MarginR, MarginV
Style: Sub,DejaVu Sans,60,2,0,0,600

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.50,0:00:02.00,Sub,,0,0,0,,HOLA
"""
    r = lint(ok, platform_spec("tiktok"), base_duration=3.0, fonts=frozenset({"dejavu sans"}))
    assert r["ok"], r["problems"]
    wide = ok.replace("PlayResX: 1080\nPlayResY: 1920", "PlayResX: 1920\nPlayResY: 1080")
    wrong = lint(wide, platform_spec("tiktok"), fonts=frozenset({"dejavu sans"}))
    assert any("aspecto" in p for p in wrong["problems"])
    late = lint(ok, platform_spec("tiktok"), base_duration=1.0, fonts=frozenset({"dejavu sans"}))
    assert any("después de la base" in p for p in late["problems"])


def test_shift_moves_every_event():
    moved = parse(shift(FIX.read_text(), 2.0))
    assert moved["events"][0]["start"] == pytest.approx(2.86) and moved["events"][0]["end"] == pytest.approx(3.64)


@ffmpeg
def test_master_burns_an_ass_overlay_with_libass(tmp_path: Path):
    from studio.gfx.composite import compose_master

    base = tmp_path / "base.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:size=1080x1920:rate=30:duration=2",
                    "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(base)], check=True)
    ass = tmp_path / "o.ass"
    ass.write_text("""[Script Info]
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, Alignment, MarginL, MarginR, MarginV
Style: Sub,DejaVu Sans,160,&H00FFFFFF,5,0,0,0

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:00.40,Sub,,0,0,0,,{\\pos(540,960)}HOLA
""")
    spec = {"resolution": [720, 1280], "fps": [30], "loudness_lufs": -14, "true_peak_dbtp": -1}

    def luma(video: Path, t: float) -> float:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                              "-vf", "scale=72:128,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return sum(raw) / len(raw)

    m = compose_master(base, [{"file": ass, "start": 0.5}], spec, tmp_path / "m.mp4")
    assert (m["width"], m["height"]) == (720, 1280)
    before, during = luma(tmp_path / "m.mp4", 0.2), luma(tmp_path / "m.mp4", 0.7)
    assert during > before + 0.5          # el texto sale a su hora (+0.5 s); relativo: la fuente cambia por máquina


def test_upload_and_ingest_accept_overlays():
    from studio.api.uploads import sniff
    from studio.medallion.ingest import kind_of_ext

    assert sniff(FIX.read_bytes()[:64]) == "ass"
    assert sniff(b"1\r\n00:00:01,000 --> 00:00:02,000\r\nhola") == "srt"
    assert kind_of_ext(".ass") == "overlay" == kind_of_ext(".SRT") and kind_of_ext(".mp4") == "video"


def test_uploaded_overlay_is_a_required_layer_of_the_master():
    from studio.models import AssetRef, CreativePlan, DeliverableSpec, TaskGraph, TaskSpec, VideoTopic, VideoTreatments
    from studio.orchestrator.treatments import apply_treatments, graph_problems

    ass = "bronze/p/2026-11-30/ia/overlay.ass"
    v = VideoTopic(id="v1", title="t", topic="t", treatments=VideoTreatments(edit="keep_edit"),
                   source_assets=[AssetRef(layer="bronze", path="bronze/p/2026-11-30/cam/a.mp4"),
                                  AssetRef(layer="bronze", path=ass, kind="overlay")])
    d = DeliverableSpec(id="d1", video_id="v1", name="R", platform="instagram_reels", duration_s=60, aspect="9:16")
    plan = apply_treatments(CreativePlan(brief_id="b", concept="c", key_message="m", look_and_feel="l",
                                         sound_direction="s", deliverables=[d]), [v])
    d = plan.deliverables[0]
    assert d.overlay_assets == [ass] and d.base_asset.endswith("a.mp4")
    bad = TaskGraph(deliverable_id="d1", tasks=[TaskSpec(id="render-master", role="finishing-editor",
                                                         objective="master")])
    assert any("grafismo subido" in p for p in graph_problems(bad, d))
    good = TaskGraph(deliverable_id="d1", tasks=[TaskSpec(id="render-master", role="finishing-editor",
                                                          objective=f"master con overlay {ass}")])
    assert graph_problems(good, d) == []


def test_qa_lints_the_ass_overlays_of_the_master_recipe(tmp_path):
    import json

    from studio.gfx.ass import lint_overlays

    master = "silver/c/v/d/master_v1.mp4"
    files = {"silver/c/v/d/master_v1.recipe.json": json.dumps(
                 {"base_path": "bronze/x/a.mp4", "overlays": [{"path": "bronze/x/o.ass", "start": 0}]}),
             "bronze/x/o.ass": FIX.read_text()}

    class Store:
        def exists(self, path, branch):
            return path in files

        def get_file(self, ref, dest):
            dest.write_text(files[ref.path])
            return dest
    bad = lint_overlays(Store(), master, "b", platform_spec("instagram_reels"), tmp_path, 76.8)
    assert bad and all(p.startswith("bronze/x/o.ass: ") for p in bad) and any("franja inferior" in p for p in bad)
    assert lint_overlays(Store(), "silver/c/v/d/master_v9.mp4", "b", platform_spec("instagram_reels"), tmp_path) == []


def test_generated_ass_follows_the_plan_and_passes_its_own_lint():
    pytest.importorskip("numpy")
    from studio.brand.library import load_kit
    from studio.gfx.ass_gen import ass_color, build_ass
    from studio.gfx.plan import make_plan
    from studio.models import Chapter, SpokenCTA, Term, TranscriptSemantics

    words = [("Hoy", 0.0, 0.3), ("montamos", 0.35, 0.8), ("el", 0.85, 0.95), ("rack.", 1.0, 1.5),
             ("La", 2.0, 2.1), ("ventilación", 2.15, 2.8), ("es", 2.85, 2.95), ("una", 3.0, 3.1),
             ("chimba,", 3.15, 3.6),
             ("pero", 3.7, 3.9), ("el", 3.95, 4.0), ("manual", 4.05, 4.4), ("paila.", 4.5, 5.0),
             ("Sígueme", 6.0, 6.4), ("para", 6.45, 6.6), ("más.", 6.65, 7.0)]
    tr = {"language": "es", "duration": 8.0, "segments": [{"start": 0, "end": 7, "text": "", "words": [
        {"word": w, "start": s, "end": e} for w, s, e in words]}]}
    sem = TranscriptSemantics(chapters=[Chapter(start=0, end=1.9, headline="EL RACK"),
                                        Chapter(start=2.0, end=5.5, headline="VENTILACIÓN")],
                              terms=[Term(text="ventilación", cls="tech"), Term(text="chimba", cls="slang"),
                                     Term(text="paila", cls="negative")],
                              cta=SpokenCTA(text="Sígueme para más", start=6.0)).model_dump(mode="json")
    params = {"hook": {"series": "S", "nodes": [["A", "na"], ["B", "nb"], ["C", "nc"]]},
              "blocks": [{"key": "b1", "label": "A", "start": {"word": "montamos"}, "title": "A"},
                         {"key": "b2", "label": "B", "start": {"word": "ventilación"}, "title": "B"},
                         {"key": "b3", "label": "C", "start": {"word": "manual"}, "title": "C"}],
              "close_card": {"title": "R", "items": [["A", "1"]], "cta": ["S"]},
              "cues": {"na": {"word": "Hoy"}, "nb": {"word": "el"}, "nc": {"word": "La"}}}
    plan = make_plan("a-b-c-explainer", params, tr, 8.0, semantics=sem)
    kit = load_kit("colombianizando").model_dump(mode="json")
    spec = platform_spec("instagram_reels")
    text = build_ass(plan, spec, kit)
    r = lint(text, spec, base_duration=8.0, spoken_cta="Sígueme para más", fonts=frozenset({"inter black"}))
    assert r["ok"], r["problems"]
    doc = parse(text)
    assert doc["info"]["PlayResX"] == "1440" and {e["style"] for e in doc["events"]} == {"Sub", "Pill"}
    assert ass_color("#2EE6FF") == "&H00FFE62E"
    tech = next(e["text"] for e in doc["events"] if "VENTILACIÓN" in e["text"] and "\\1a&H00&}VENTILACIÓN" in e["text"])
    assert ass_color(kit["colors"]["accent_tech"]) in tech                 # término técnico en su color
    neg = next(e["text"] for e in doc["events"] if "\\1a&H00&}PAILA" in e["text"])
    assert ass_color(kit["colors"]["error"]) in neg                         # juicio negativo en rojo
    assert [plain(e["text"]) for e in doc["events"] if e["style"] == "Pill"] == ["EL RACK", "VENTILACIÓN",
                                                                                 "SÍGUEME PARA MÁS"]
