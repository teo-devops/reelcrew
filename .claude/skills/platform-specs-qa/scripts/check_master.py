#!/usr/bin/env python3
"""Check técnico de un master contra config/platforms.yaml (la misma medida que el QA determinista).

Uso: check_master.py <video> <plataforma> [<base>]
  <base>: vídeo base de un entregable overlay_on_base -> comprueba que quedó intacta (duración) y
          admite negros solo donde la base ya los tenía (p.ej. un fundido de salida del talento).
Mide resolución, fps (admitidos y nunca por encima de la base), códec y pix_fmt, bitrate (mín./máx.),
duración, loudness, true peak y tramos en negro. Sale con 1 si algo no cumple.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from studio.gfx.composite import _fps, measure, probe  # noqa: E402
from studio.platforms import platform_spec, spec_check  # noqa: E402


def main(video: str, platform: str, base: str | None = None) -> int:
    spec = platform_spec(platform)
    b = Path(base) if base else None
    m = measure(Path(video), blacks=True, base=b)
    source_fps = None
    if b:
        bv = next(s for s in probe(b)["streams"] if s["codec_type"] == "video")
        source_fps = round(_fps(bv), 3)
    checks = {k: {"passed": not v, "detail": "; ".join(v) or "ok"}
              for k, v in spec_check(m, spec, source_fps=source_fps).items()}
    if b:
        bdur = float(probe(b)["format"]["duration"])
        ok = abs(m["duration_s"] - bdur) <= 0.15
        checks["base_intact"] = {"passed": ok, "detail": f"{m['duration_s']:.2f}s vs base {bdur:.2f}s"}
    passed = all(c["passed"] for c in checks.values())
    print(json.dumps({"platform": platform, "passed": passed, "measured": m, "checks": checks},
                     indent=2, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
