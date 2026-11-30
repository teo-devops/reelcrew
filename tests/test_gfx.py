"""Grafismo como capa (gfx.overlay): plan por palabras, render determinista, zonas protegidas y master
sobre la base intacta. Necesita el extra `gfx` (pycairo, numpy, pillow), ffmpeg y las fuentes Inter/DejaVu."""

import json
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cairo")
Image = pytest.importorskip("PIL.Image")

from studio.gfx.brand import load_brand  # noqa: E402
from studio.gfx.composite import compose_master, probe  # noqa: E402
from studio.gfx.cues import CueError  # noqa: E402
from studio.gfx.plan import make_plan, summary  # noqa: E402
from studio.gfx.render import build_scene, frame_rgba, render_overlay  # noqa: E402
from studio.gfx.templates import list_overlay_templates  # noqa: E402
from studio.platforms import choose_route, platform_spec  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "gfx"


@pytest.fixture(scope="module")
def ref_plan():
    tr = json.loads((FIX / "llm_agent_harness_transcript.json").read_text(encoding="utf-8"))
    return make_plan("llm-agent-harness", None, tr, 108.03)


def _words(*items):
    """Transcripción sintética en formato silver: (palabra, inicio)."""
    return {"duration": 6.0, "segments": [{"start": 0, "end": 6, "text": "", "words": [
        {"start": s, "end": s + 0.25, "word": " " + w} for w, s in items]}]}


def test_templates_are_listed():
    t = list_overlay_templates()
    assert {"llm-agent-harness", "a-b-c-explainer"} <= set(t)
    assert all(v["engine"] == "reelkit" for k, v in t.items() if k in ("llm-agent-harness", "a-b-c-explainer"))


def test_plan_binds_blocks_and_cues_to_words(ref_plan):
    s = summary(ref_plan)
    assert s["segments"]["llm"][0] == pytest.approx(15.02, abs=0.01)
    assert s["segments"]["agent"][0] == pytest.approx(53.2, abs=0.01)
    assert s["segments"]["harness"][0] == pytest.approx(88.62, abs=0.01)
    assert s["cues"]["fw_langgraph"] == pytest.approx(66.4, abs=0.05)   # corregido por el glosario
    assert ref_plan["timeline"]["chunks"], "sin golpes de subtítulo"


def test_cue_without_word_fails_with_reason():
    params = {"blocks": [{"key": "b1", "label": "A", "start": {"word": "hola"}},
                         {"key": "b2", "label": "B", "start": {"word": "mundo"}},
                         {"key": "b3", "label": "C", "start": {"word": "inexistente"}}],
              "hook": {"series": "X", "nodes": [["A", "a"]]},
              "close_card": {"title": "T", "items": [], "cta": ["G", "S"]},
              "cues": {}}
    with pytest.raises(CueError, match="inexistente"):
        make_plan("a-b-c-explainer", params, _words(("hola", 0.5), ("mundo", 2.0)), 6.0)


def test_reference_frames_are_stable(ref_plan):
    """Regresión visual del episodio publicado: cairo es determinista; tolerancia por fuentes."""
    scene = build_scene(ref_plan)
    for png in sorted(FIX.glob("llm_agent_harness_*.png")):
        t = float(png.stem.split("_")[-1])
        got = Image.fromarray(frame_rgba(scene, t)[..., [2, 1, 0, 3]]).resize((270, 480), Image.LANCZOS)
        diff = np.abs(np.asarray(got, np.int16) - np.asarray(Image.open(png), np.int16)).mean()
        assert diff < 3.0, f"{png.name}: el grafismo cambió (diferencia media {diff:.2f})"


def test_overlay_never_enters_face_or_subtitle_zones(ref_plan):
    zones = load_brand("colombianizando")["overlay"]
    face, subs = zones["face_zone"], zones["subtitle_band"]
    scene = build_scene(ref_plan)
    for i in range(0, int(ref_plan["timeline"]["duration"] * 30), 10):
        alpha = frame_rgba(scene, i / 30)[..., 3]
        assert alpha[face[0]:face[1]].max() <= 8, f"grafismo sobre la cara en t={i / 30:.2f}s"
        assert alpha[subs[0]:subs[1]].max() <= 8, f"grafismo sobre los subtítulos en t={i / 30:.2f}s"


def test_routes():
    r = choose_route("gfx.overlay")
    assert (r["provider"], r["queue"], r["activity"]) == ("reelkit", "studio-media", "render_overlay_reelkit")
    with pytest.raises(ValueError):          # sin worker gfx-html configurado no se ofrece
        choose_route("gfx.overlay", explicit="hyperframes")
    m = choose_route("render.master", explicit="ffmpeg")
    assert (m["queue"], m["activity"]) == ("studio-media", "render_master_ffmpeg")


def test_render_overlay_and_master_keep_base(tmp_path: Path):
    base = tmp_path / "base.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(base)], check=True)
    params = {"hook": {"series": "SERIE", "nodes": [["A", "na"], ["B", "nb"], ["C", "nc"]]},
              "blocks": [{"key": "b1", "label": "A", "start": {"word": "primero"}, "title": "Concepto A",
                          "points": [{"text": "detalle", "cue": "p1"}]},
                         {"key": "b2", "label": "B", "start": {"word": "segundo"}, "title": "Concepto B"},
                         {"key": "b3", "label": "C", "start": {"word": "tercero"}, "title": "Concepto C"}],
              "close_card": {"title": "RESUMEN", "items": [["A", "1"], ["B", "2"], ["C", "3"]],
                             "cta": ["GUARDA", "SIGUE"]},
              "cues": {"na": {"word": "uno"}, "nb": {"word": "dos"}, "nc": {"word": "tres"}, "p1": {"word": "detalle"}}}
    tr = _words(("uno", 0.2), ("dos", 0.5), ("tres", 0.8), ("primero", 1.2), ("detalle", 1.8),
                ("segundo", 2.5), ("tercero", 3.6), ("fin.", 4.8))
    plan = make_plan("a-b-c-explainer", params, tr, 6.0)
    ov = render_overlay(plan, tmp_path / "overlay.mov", "mov")
    v = next(s for s in probe(ov)["streams"] if s["codec_type"] == "video")
    assert v["pix_fmt"] == "argb" and (v["width"], v["height"]) == (1080, 1920)
    m = compose_master(base, [{"file": ov, "start": 0}], platform_spec("instagram_reels"), tmp_path / "master.mp4")
    # Instagram se entrega en 2K a los fps de la fuente (30 aquí), con el suelo de bitrate del perfil
    assert (m["width"], m["height"], m["codec"], m["pix_fmt"]) == (1440, 2560, "h264", "yuv420p")
    assert m["fps"] == 30 and m["video_mbps"] >= platform_spec("instagram_reels")["min_bitrate_mbps"]
    assert abs(m["duration_s"] - m["base_duration_s"]) < 0.15
    assert abs(m["loudness_lufs"] - (-14)) <= 1.5


def test_burned_captions_stay_in_subtitle_band(ref_plan):
    """captions.burn: los golpes del plan se quedan en la franja de subtítulos y nunca pisan la cara."""
    zones = load_brand("colombianizando")["overlay"]
    face, subs = zones["face_zone"], zones["subtitle_band"]
    plan = {**ref_plan, "params": {**ref_plan["params"], "captions": {"burn": True}}}
    try:
        scene = build_scene(plan)
        hits = 0
        for c in plan["timeline"]["chunks"][:40:4]:
            alpha = frame_rgba(scene, (c["show"] + c["hide"]) / 2)[..., 3]
            assert alpha[face[0]:face[1]].max() <= 8, f"subtítulo sobre la cara: «{c['text']}»"
            hits += int(alpha[subs[0]:subs[1]].max() > 200)
            assert alpha[subs[1] + 40:].max() <= 8, "subtítulo por debajo de la franja"
        assert hits >= 8, "no se ven los subtítulos en la franja"
    finally:
        build_scene(ref_plan)          # el módulo de escena es global: deja el estado sin subtítulos


def test_subtitle_chunks_never_cross_an_edit_cut():
    """«...model para | Sígueme para...»: sin el corte, el golpe juntaba palabras de dos planos."""
    from studio.gfx.cues import chunk

    ws = [{"w": w, "s": s, "e": s + 0.25} for w, s in
          [("al", 27.6), ("modelo", 27.9), ("para", 28.86), ("Sígueme", 29.2), ("para", 29.6), ("más", 29.9)]]
    joined = [" ".join(x["w"] for x in g) for g in chunk(ws, {})]
    assert any("para Sígueme" in j for j in joined)          # el fallo, sin cortes
    split = [" ".join(x["w"] for x in g) for g in chunk(ws, {"cuts": [29.17]})]
    assert not any("para Sígueme" in j for j in split) and any(j.startswith("Sígueme") for j in split)


def test_two_line_captions_stay_inside_the_band_bottom_and_off_the_face(ref_plan):
    """Un golpe de dos líneas en una banda baja (1380-1470) no puede bajar de 1470 (UI de Reels) ni subir a la cara."""
    plan = {**ref_plan, "params": {**ref_plan["params"], "captions": {"burn": True, "band": [1380, 1470]}},
            "timeline": {**ref_plan["timeline"], "chunks": [
                {"seg": "close", "text": "Sígueme para [c:desenredar más la pita].", "start": 1.0, "end": 3.0,
                 "show": 1.0, "hide": 3.0}]}}
    try:
        scene = build_scene(plan)
        alpha = frame_rgba(scene, 2.0)[..., 3]
        rows = np.where(alpha[1200:1700].max(axis=1) > 40)[0] + 1200
        assert rows.size, "no se ve el subtítulo"
        assert rows.max() <= 1470 + 4, f"baja hasta {rows.max()}"
        assert rows.min() >= 1345 - 4, f"sube hasta {rows.min()} (cara)"
    finally:
        build_scene(ref_plan)


def test_overlay_draws_at_delivery_resolution(tmp_path: Path, ref_plan):
    """Con la resolución de entrega el overlay se rasteriza a 1440x2560 (vectorial), no se reescala después,
    y el dibujo es el mismo que a 1080 (misma composición, más píxeles)."""
    from studio.gfx import scene as sc

    plan = {**ref_plan, "timeline": {**ref_plan["timeline"], "duration": 0.2}}
    ov = render_overlay(plan, tmp_path / "ov.mov", "mov", fps=10, size=(1440, 2560))
    v = next(s for s in probe(ov)["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1440, 2560) and sc.SCALE == 1.0       # la escala no se queda puesta
    scene = build_scene(ref_plan)
    t = ref_plan["timeline"]["segs"]["close"][0] + 1.0
    small = frame_rgba(scene, t)
    sc.SCALE = 4 / 3
    try:
        big = frame_rgba(scene, t)
    finally:
        sc.SCALE = 1.0
    assert big.shape == (2560, 1440, 4)
    down = np.asarray(Image.fromarray(big[..., 3]).resize((1080, 1920), Image.BILINEAR), dtype=np.float32)
    assert np.abs(down - small[..., 3].astype(np.float32)).mean() < 6           # misma cobertura de alfa
    with pytest.raises(ValueError):
        render_overlay(plan, tmp_path / "x.mov", "mov", size=(1080, 1080))
