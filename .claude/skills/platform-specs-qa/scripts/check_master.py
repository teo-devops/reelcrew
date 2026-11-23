#!/usr/bin/env python3
"""Check técnico de un master contra config/platforms.yaml. Uso: check_master.py <video> <plataforma>"""

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def main(video: str, platform: str) -> int:
    spec = yaml.safe_load((ROOT / "config" / "platforms.yaml").read_text())[platform]
    probe = json.loads(run(["ffprobe", "-v", "error", "-print_format", "json",
                            "-show_format", "-show_streams", video]).stdout)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    num, den = (int(x) for x in v["r_frame_rate"].split("/"))
    fps = round(num / den, 2)
    dur = float(probe["format"]["duration"])
    ld = run(["ffmpeg", "-hide_banner", "-nostats", "-i", video, "-filter_complex",
              "ebur128=peak=true", "-f", "null", "-"]).stderr
    lufs = float(re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", ld)[-1])
    peaks = re.findall(r"Peak:\s+(-?\d+(?:\.\d+)?) dBFS", ld)
    tp = float(peaks[-1]) if peaks else None
    black = run(["ffmpeg", "-hide_banner", "-i", video, "-vf", "blackdetect=d=0.2:pix_th=0.05",
                 "-an", "-f", "null", "-"]).stderr.count("black_start")

    checks = {
        "resolution": ([v["width"], v["height"]] == spec["resolution"], f"{v['width']}x{v['height']}"),
        "fps": (any(abs(fps - f) < 0.05 for f in spec["fps"]) or fps in (23.98, 29.97, 59.94), str(fps)),
        "duration": (dur <= spec.get("max_duration_s", 1e9), f"{dur:.2f}s"),
        "codec": (v["codec_name"] == spec["codec"], v["codec_name"]),
        "loudness": (abs(lufs - spec["loudness_lufs"]) <= 1, f"{lufs} LUFS"),
        "true_peak": (tp is None or tp <= spec["true_peak_dbtp"], f"{tp} dBTP"),
        "black_frames": (black == 0, f"{black} segmentos"),
    }
    report = {k: {"passed": ok, "detail": d} for k, (ok, d) in checks.items()}
    print(json.dumps({"platform": platform, "passed": all(ok for ok, _ in checks.values()),
                      "checks": report}, indent=2, ensure_ascii=False))
    return 0 if all(ok for ok, _ in checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
