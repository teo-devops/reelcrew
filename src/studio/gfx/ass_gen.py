"""Motor `ass` de gfx.overlay (ADR-0011): el plan de grafismo -> un overlay ASS que libass quema en el master.

Lo que hace el overlay de referencia (palabra a palabra con la activa opaca, color por clase de término, pastillas
por capítulo y CTA) pero calculado, no a mano, y sin sus fallos: la franja de subtítulos y las pastillas quedan
SIEMPRE fuera de las zonas que tapa la interfaz de la red, la fuente es la del brand kit (instalada) y el CTA
rotulado es el hablado (semantics.json), así que el lint pasa por construcción.
"""

from __future__ import annotations

import re
from typing import Any

from studio.gfx.ass import s2t
from studio.platforms import safe_zone_px
from studio.transcript.view import norm

ACTIVE, PENDING = "&H00&", "&H8C&"
POP_IN = r"\fscx62\fscy62\t(0,90,\fscx108\fscy108)\t(90,170,\fscx100\fscy100)"
EMPHASIS = r"\fscx106\fscy106\t(0,140,\fscx100\fscy100)"
FADE_OUT = r"\fad(0,90)"


def ass_color(hex_color: str) -> str:
    """#RRGGBB -> &H00BBGGRR (ASS guarda los colores al revés)."""
    h = hex_color.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper() if len(h) == 6 else "&H00FFFFFF"


def _classes(text: str) -> list[str]:
    """Clase de cada palabra de un golpe con marcas [k:…]/[c:…] (k = técnica, c = local, '' = normal)."""
    out: list[str] = []
    for m in re.finditer(r"\[(k|c):([^\]]+)\]|(\S+)", text):
        if m.group(3) is not None:
            out.append("")
        else:
            out += [m.group(1)] * len(m.group(2).split())
    return out


def _esc(t: str) -> str:
    return t.replace("{", "(").replace("}", ")").replace("\\", "/")


def split_chunks(chunks: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    """Golpes de como mucho `n` palabras (estilo de referencia), sin juntar palabras de golpes distintos."""
    out: list[dict[str, Any]] = []
    for ch in chunks:
        words = ch.get("words") or []
        if len(words) <= n:
            out.append(ch)
            continue
        cls = _classes(ch["text"])
        cls = cls if len(cls) == len(words) else [""] * len(words)
        groups = [list(range(i, min(i + n, len(words)))) for i in range(0, len(words), n)]
        for gi, g in enumerate(groups):
            ws = [words[i] for i in g]
            text = " ".join(f"[{cls[i]}:{words[i]['w']}]" if cls[i] else words[i]["w"] for i in g)
            nxt = words[groups[gi + 1][0]]["s"] if gi + 1 < len(groups) else None
            out.append({**ch, "text": text, "words": ws, "start": ws[0]["s"], "end": ws[-1]["e"],
                        "show": ch["show"] if gi == 0 else ws[0]["s"] - 0.02,
                        "hide": (nxt - 0.02) if nxt is not None else ch["hide"]})
    return out


ANIMATIONS = {"pop": POP_IN, "bounce": POP_IN, "karaoke": POP_IN, "none": "", "fade": r"\fad(80,0)",
              "typewriter": "", "slide": r"\fad(60,0)", "other": POP_IN}


def build_ass(plan: dict[str, Any], spec: dict[str, Any], brand: dict[str, Any]) -> str:
    """`plan["params"]["style"]` (de un estilo de referencia, benchmark.apply.style_to_params): banda, tamaño,
    mayúsculas, palabras por golpe y animación del subtítulo de la referencia, ya dentro de nuestras safe zones."""
    W, H = spec["resolution"]
    zone = safe_zone_px(spec)
    colors = brand.get("colors", {})
    font = (brand.get("fonts") or {}).get("display") or "DejaVu Sans"
    col = {"": ass_color(colors.get("text", "#FFFFFF")), "k": ass_color(colors.get("accent_tech", "#3DFFA2")),
           "c": ass_color(colors.get("accent_local", "#FFC233")), "negative": ass_color(colors.get("error", "#FF4545")),
           "positive": ass_color(colors.get("ok", "#3DDC97"))}
    ink = ass_color(colors.get("ink", "#080D17"))
    style = ((plan.get("params") or {}).get("style") or {}).get("captions") or {}
    fs = int(style.get("font_size") or round(W * 0.075))                  # 108 px a 1440, 81 a 1080
    sub_y = int(style.get("y") or H - zone.get("bottom_px", 0) - round(fs * 0.9))   # por encima de la zona inferior
    upper = bool(style.get("uppercase", True))
    pop_in = ANIMATIONS.get(str(style.get("animation") or "pop"), POP_IN)
    chunks = plan["timeline"]["chunks"]
    if style.get("words_per_hit"):
        chunks = split_chunks(chunks, int(style["words_per_hit"]))
    pill_fs = round(W * 0.05)
    pill_y = zone.get("top_px", 0) + round(pill_fs * 1.1)
    max_w = W - 2 * max(zone.get("right_px", 0), round(W * 0.06))
    judged = {norm(t.get("canonical") or t["text"]): t["cls"] for t in plan.get("terms", [])
              if t.get("cls") in ("negative", "positive")}

    lines = ["[Script Info]", "; Generado por la plataforma (motor ass, ADR-0011) desde el plan de grafismo",
             "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2",
             "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
             "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
             "MarginL, MarginR, MarginV, Encoding",
             f"Style: Sub,{font},{fs},{col['']},{col['']},{ink},&H64000000,0,0,0,0,100,100,1,0,1,"
             f"{max(4, fs // 18)},{max(3, fs // 24)},5,0,0,0,1",
             f"Style: Pill,{font},{pill_fs},{col['']},{col['']},{ink},{ink},0,0,0,0,100,100,1,0,3,"
             f"{round(pill_fs * 0.35)},0,5,0,0,0,1",
             "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    for ch in chunks:
        words = ch.get("words") or []
        if not words:
            continue
        cls = _classes(ch["text"])
        cls = cls if len(cls) == len(words) else [""] * len(words)
        cls = [judged.get(norm(w["w"]), c) for w, c in zip(words, cls, strict=True)]
        size = min(fs, int(max_w / max(1, len(" ".join(w["w"] for w in words))) / 0.58))
        for k, w in enumerate(words):
            start = ch["show"] if k == 0 else w["s"]
            end = words[k + 1]["s"] if k + 1 < len(words) else ch["hide"]
            if end - start < 0.02:
                continue
            fx = pop_in if k == 0 else (EMPHASIS if cls[k] else "")
            fx += FADE_OUT if k + 1 == len(words) else ""
            parts = []
            for j, x in enumerate(words):
                c = col.get(cls[j], col[""]) if j <= k else col[""]
                shown = x["w"].upper() if upper else x["w"]
                parts.append(f"{{\\1c{c}\\1a{ACTIVE if j <= k else PENDING}}}{_esc(shown)}")
            text = f"{{\\an5\\pos({W // 2},{sub_y})\\fs{size}{fx}}}" + " ".join(parts)
            lines.append(f"Dialogue: 30,{s2t(start)},{s2t(end)},Sub,,0,0,0,,{text}")

    for chap in plan.get("chapters", []):
        head = _esc(str(chap.get("headline", "")).upper())
        if not head:
            continue
        a, b = float(chap["start"]) + 0.1, float(chap["end"]) - 0.1
        lines.append(f"Dialogue: 20,{s2t(a)},{s2t(b)},Pill,,0,0,0,,{{\\an5\\pos({W // 2},{pill_y})"
                     f"\\fscx35\\fscy35\\t(0,120,\\fscx110\\fscy110)\\t(120,220,\\fscx100\\fscy100)\\fad(70,160)}}{head}")
    cta = plan.get("cta") or {}
    if cta.get("text"):
        a = max(float(cta.get("start", 0)), float(plan["timeline"]["duration"]) - 3.0)
        lines.append(f"Dialogue: 21,{s2t(a)},{s2t(plan['timeline']['duration'])},Pill,,0,0,0,,"
                     f"{{\\an5\\pos({W // 2},{pill_y + round(pill_fs * 2.4)})\\1c{col['c']}\\fad(120,0)}}"
                     f"{_esc(str(cta['text']).upper())}")
    return "\n".join(lines) + "\n"
