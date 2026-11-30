"""Entrega a redes: perfiles de config/platforms.yaml, fps de la fuente sin inventar fotogramas, bitrate
objetivo, HDR -> SDR y el QA determinista (spec_check) que comparten render, QA y MCP."""

import shutil
import subprocess
from pathlib import Path

import pytest

from studio.platforms import (
    delivery_fps,
    layout_scale,
    platform_spec,
    safe_zone_px,
    spec_check,
    spec_problems,
    target_bitrate_mbps,
)

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="necesita ffmpeg")


def test_instagram_delivers_2k_at_source_fps_and_1080p30_lite():
    ig, lite = platform_spec("instagram_reels"), platform_spec("instagram_reels_1080")
    assert ig["resolution"] == [1440, 2560] and lite["resolution"] == [1080, 1920]
    assert delivery_fps(60, ig) == 60 and delivery_fps(59.94, ig) == 59.94 and delivery_fps(24, ig) == 24
    assert delivery_fps(23.976, ig) == 23.976
    assert delivery_fps(60, lite) == 30                       # la ligera nunca pasa de 30
    assert delivery_fps(48, ig) == 30                         # nunca por encima de la fuente
    assert delivery_fps(12, ig) == 23.976                     # por debajo de todo: el menor admitido
    assert target_bitrate_mbps(ig, 30) == 24 and target_bitrate_mbps(ig, 60) == 36
    assert target_bitrate_mbps(platform_spec("tiktok"), 30) is None   # sin tabla: CRF


def test_safe_zone_scales_from_the_1080_reference():
    ig = platform_spec("instagram_reels")
    assert layout_scale(ig) == pytest.approx(4 / 3)
    assert safe_zone_px(ig) == {"top_px": 293, "bottom_px": 600, "right_px": 160}
    assert safe_zone_px(platform_spec("tiktok"))["top_px"] == 150


def test_spec_check_names_each_problem():
    ig = platform_spec("instagram_reels")
    good = {"width": 1440, "height": 2560, "fps": 60.0, "codec": "h264", "pix_fmt": "yuv420p", "video_mbps": 30,
            "duration_s": 30, "loudness_lufs": -14.2, "true_peak_dbtp": -1.6, "black_segments": []}
    assert spec_problems(good, ig, source_fps=60) == []
    bad = {**good, "width": 1080, "height": 1920, "fps": 60.0, "pix_fmt": "yuv420p10le", "video_mbps": 9.5,
           "loudness_lufs": -11, "true_peak_dbtp": -0.2, "black_segments": [[3.0, 3.6]]}
    c = spec_check(bad, ig, source_fps=30)
    assert c["resolution"] and c["codec"] and c["video_bitrate"] and c["loudness"] and c["true_peak"]
    assert c["black_frames"] and any("inventados" in p for p in c["fps"]) and not c["duration"]


def _clip(path: Path, *, size: str, rate: str, hlg: bool = False, dur: int = 2) -> Path:
    vf = ["-vf", "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc"] if hlg else []
    tags = (["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc"] if hlg else [])
    src = f"testsrc2=size={size}:rate={rate}:duration={dur}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src,
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}", *vf, "-c:v", "libx264",
                    "-pix_fmt", "yuv420p10le" if hlg else "yuv420p", *tags, "-c:a", "aac", "-shortest", str(path)],
                   check=True)
    return path


@ffmpeg
def test_hdr_60fps_source_comes_out_sdr_2k60_with_bitrate_floor(tmp_path: Path):
    """Un original tipo iPhone (HLG 10 bit, 60 fps) sale a 1440x2560@60, SDR Rec.709 8 bit, ≥ suelo."""
    from studio.gfx.composite import compose_master, probe

    src = _clip(tmp_path / "iphone.mp4", size="1080x1920", rate="60", hlg=True)
    ig = platform_spec("instagram_reels")
    m = compose_master(src, [], ig, tmp_path / "master.mp4")
    v = next(s for s in probe(tmp_path / "master.mp4")["streams"] if s["codec_type"] == "video")
    assert m["source_hdr"] and m["source_fps"] == 60 and m["fps"] == 60
    assert (v["color_transfer"], v["pix_fmt"]) == ("bt709", "yuv420p")
    assert spec_problems(m, ig, source_fps=m["source_fps"]) == []


@ffmpeg
def test_deterministic_qa_fails_a_master_out_of_spec(tmp_path: Path):
    """El QA determinista mide de verdad: un 1080p sin normalizar no pasa como Reel 2K."""
    from studio.orchestrator.activities import deterministic_checks

    bad = _clip(tmp_path / "bad.mp4", size="1080x1920", rate="30")
    checks = {c.name: c for c in deterministic_checks(bad, platform_spec("instagram_reels"))}
    assert not checks["resolution"].passed and "1080x1920" in checks["resolution"].detail
    assert checks["fps"].passed and checks["codec"].passed
    assert set(checks) == {"resolution", "fps", "codec", "video_bitrate", "duration", "loudness", "true_peak",
                           "black_frames"}
