"""Benchmark de estilo (ADR-0012): las medidas, sobre casos cuya respuesta se conoce de antemano."""

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from studio.benchmark.measure import (
    classify_transition,
    is_subtitle,
    keyframe_times,
    palette,
    rhythm,
    speech,
    text_events,
)

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="necesita ffmpeg")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def test_rhythm_from_cuts():
    r = rhythm([1.5, 3.0, 4.5], 6.0)
    assert r["shots"] == 4 and r["asl_s"] == 1.5 and r["cuts_per_min"] == 30.0
    assert r["hook_cuts"] == 1 and r["cuts_per_5s"] == [3, 0]
    assert rhythm([], 10.0)["shots"] == 1


def test_speech_from_sentences():
    sents = {"sentences": [
        {"pause_before": 0.0, "words": [{"s": 0.4, "e": 0.8, "w": "Hola"},
                                        {"s": 0.9, "e": 1.3, "w": "eh", "filler": True}]},
        {"pause_before": 1.2, "words": [{"s": 3.5, "e": 4.0, "w": "rack"}]}]}
    s = speech(sents, 6.0)
    assert s["words"] == 3 and s["wpm"] == 30.0 and s["filler_ratio"] == pytest.approx(0.333, abs=0.001)
    assert s["first_word_s"] == 0.4 and s["hook_text"] == "Hola eh" and s["mean_pause_s"] == 1.2


def test_transition_classes():
    flat = [0.4] * 9
    assert classify_transition(flat, [0.0] * 3 + [0.6] + [0.0] * 4, [100.0] * 9) == "cut"
    assert classify_transition([0.4, 0.4, 0.6, 0.98, 0.6, 0.4, 0.4], [0.1] * 6, [100.0] * 7) == "flash"
    assert classify_transition([0.4, 0.3, 0.1, 0.02, 0.1, 0.3, 0.4], [0.1] * 6, [100.0] * 7) == "fade"
    assert classify_transition(flat, [0.1] * 8, [100, 100, 20, 10, 20, 100, 100, 100, 100]) == "whip"
    assert classify_transition(flat, [0.02, 0.12, 0.14, 0.15, 0.13, 0.11, 0.02, 0.01], [100.0] * 9) == "dissolve"


def test_text_events_group_frames_and_tell_subtitles_from_titles():
    box = [[10, 700], [200, 700], [200, 740], [10, 740]]
    item = lambda t: {"text": t, "score": 0.9, "box": box, "h": 960, "w": 540}   # noqa: E731
    samples = [(0.0, [item("HOLA MUNDO"), item("FASE 1")]), (0.33, [item("HOLA MUNDO"), item("FASE 1")]),
               (0.66, [item("FASE 1")]), (1.0, [item("ADIÓS")])]
    evs = text_events(samples, 1 / 3)
    assert [e["text"] for e in evs] == ["HOLA MUNDO", "FASE 1", "ADIÓS"]
    assert evs[1]["end"] == pytest.approx(1.0, abs=0.01)
    words = [{"s": 0.1, "e": 0.4, "w": "hola"}, {"s": 0.45, "e": 0.8, "w": "mundo"}]
    assert is_subtitle(evs[0], words) and not is_subtitle(evs[1], words)


def test_palette_finds_the_dominant_colours():
    red = np.zeros((64, 64, 3), np.uint8)
    red[..., 0] = 230
    blue = np.zeros((64, 64, 3), np.uint8)
    blue[..., 2] = 220
    pal = palette([red, red, red, blue], k=2)
    assert pal[0]["hex"] == "#E60000" and pal[0]["share"] == pytest.approx(0.75, abs=0.02)


def test_keyframes_cover_hook_shots_and_titles():
    ts = keyframe_times({"text": {"title_events": [{"t": 7.0}]}}, [4.0, 8.0], 12.0)
    assert ts[:7] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0] and 6.0 in ts and 7.2 in ts and 10.0 in ts
    assert len(keyframe_times({}, [i * 0.2 for i in range(1, 400)], 80.0, cap=60)) == 60


def _synthetic(tmp: Path) -> Path:
    """4 planos de 1,5 s (fuentes distintas), un rótulo fijo arriba y un subtítulo abajo, 540x960 a 30 fps."""
    srcs = ["testsrc2", "smptehdbars", "testsrc", "rgbtestsrc"]
    segs = []
    for i, s in enumerate(srcs):
        seg = tmp / f"s{i}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{s}=size=540x960:rate=30:duration=1.5",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(seg)], check=True)
        segs.append(seg)
    lst = tmp / "l.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in segs))
    joined = tmp / "j.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(joined)], check=True)
    out = tmp / "ref.mp4"
    draw = (f"drawtext=fontfile={FONT}:text='FASE UNO':fontsize=56:fontcolor=white:box=1:boxcolor=black:"
            f"x=(w-tw)/2:y=120,"
            f"drawtext=fontfile={FONT}:text='HOLA MUNDO':fontsize=60:fontcolor=yellow:box=1:boxcolor=black:"
            f"x=(w-tw)/2:y=h*0.72:enable='lt(t,3)'")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(joined), "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=6", "-vf", draw, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


@ffmpeg
def test_measure_video_on_a_known_reference(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("rapidocr_onnxruntime")
    if not Path(FONT).exists():
        pytest.skip("sin DejaVu Sans Bold")
    from studio.benchmark.measure import measure_video
    from studio.edge.transcribe_worker import detect_scenes

    ref = _synthetic(tmp_path)
    scenes = detect_scenes(ref)
    words = [{"s": 0.2, "e": 0.6, "w": "Hola"}, {"s": 0.7, "e": 1.1, "w": "mundo"}]
    m = measure_video(ref, {"sentences": [{"pause_before": 0, "words": words}]}, scenes)
    assert not m["errors"], m["errors"]
    assert m["rhythm"]["shots"] == 4 and m["rhythm"]["asl_s"] == pytest.approx(1.5, abs=0.1)
    subs, titles = m["text"]["subtitles"], m["text"]["titles"]
    assert subs["count"] >= 1 and subs["band_y"] == pytest.approx(0.75, abs=0.05) and subs["uppercase"] == 1.0
    assert titles["count"] >= 1 and titles["band_y"] < 0.2
    assert m["transitions"]["share"].get("cut", 0) >= 0.66
    assert m["color"]["palette"] and m["audio"]["has_audio"]


@ffmpeg
def test_punch_in_is_detected(tmp_path):
    pytest.importorskip("cv2")
    from studio.benchmark.measure import motion

    still = tmp_path / "still.png"                 # misma imagen: el único cambio es el salto de escala
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=540x960", "-frames:v", "1",
                    str(still)], check=True)
    clip = tmp_path / "zoom.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "1", "-i", str(still), "-loop", "1", "-t", "1",
                    "-i", str(still), "-filter_complex",
                    "[0:v]format=yuv420p,setsar=1[a];[1:v]crop=iw/1.12:ih/1.12,scale=540:960,format=yuv420p,"
                    "setsar=1[z];[a][z]concat=n=2:v=1:a=0,fps=30",
                    "-c:v", "libx264", str(clip)], check=True)
    mv = motion(clip, [], 2.0)
    assert mv["punch_ins"] >= 1 and mv["mean_punch_scale"] == pytest.approx(1.12, abs=0.03)
