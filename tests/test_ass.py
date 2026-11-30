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
    assert luma(tmp_path / "m.mp4", 0.7) > 3 > luma(tmp_path / "m.mp4", 0.2)   # el texto sale a su hora (+0.5 s)


def test_upload_and_ingest_accept_overlays():
    from studio.api.uploads import sniff
    from studio.medallion.ingest import kind_of_ext

    assert sniff(FIX.read_bytes()[:64]) == "ass"
    assert sniff(b"1\r\n00:00:01,000 --> 00:00:02,000\r\nhola") == "srt"
    assert kind_of_ext(".ass") == "overlay" == kind_of_ext(".SRT") and kind_of_ext(".mp4") == "video"
