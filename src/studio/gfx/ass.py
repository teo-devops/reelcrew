"""ASS (Advanced SubStation Alpha) como capa de grafismo (ADR-0011).

Texto vectorial que libass renderiza a la resolución de entrega dentro del master (`ass` de ffmpeg): ligero,
editable a mano e inspeccionable. Aquí: un parser mínimo (sin dependencias), el lint que se pasa a todo overlay
ASS (venga de fuera o lo genere la plataforma) y utilidades para componerlo.

El lint mide lo que una persona tarda en ver y la red castiga:
  - texto dentro de las zonas que tapa la interfaz de la red (`safe_zone_px`), con la caja aproximada por tamaño
    de fuente y longitud;
  - fuentes que no están instaladas (libass las sustituye en silencio);
  - eventos que acaban después de la base; un PlayRes con otro aspecto que el de la plataforma;
  - un CTA rotulado que no dice lo mismo que el hablado.
"""

from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

_TAGS = re.compile(r"\{[^}]*\}")
_TIME = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{1,3})")
CHAR_W = 0.58          # anchura media de un carácter en mayúsculas sans bold, en fracciones del tamaño de fuente
CTA_HINT = re.compile(r"\b(s[ií]gue(me|nos)|suscr[ií]bete|follow|subscribe|comenta|comparte|guarda)\b", re.I)


def t2s(t: str) -> float:
    m = _TIME.match(t.strip())
    if not m:
        raise ValueError(f"Tiempo ASS no válido: {t!r}")
    h, mi, s, frac = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(frac.ljust(3, "0")[:3]) / 1000


def s2t(x: float) -> str:
    x = max(0.0, x)
    cs = round(x * 100)
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def parse(text: str) -> dict[str, Any]:
    """{info: {...}, styles: {nombre: {campo: valor}}, events: [{layer, start, end, style, text, raw}]}"""
    info: dict[str, str] = {}
    styles: dict[str, dict[str, str]] = {}
    events: list[dict[str, Any]] = []
    section, fmt_styles, fmt_events = "", [], []
    for line in text.lstrip("\ufeff").splitlines():
        line = line.rstrip("\r")
        if line.startswith("[") and line.endswith("]"):
            section = line.lower()
            continue
        if not line or line.startswith(";") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        val = val.strip()
        if section == "[script info]":
            info[key.strip()] = val
        elif section in ("[v4+ styles]", "[v4 styles]"):
            if key == "Format":
                fmt_styles = [f.strip() for f in val.split(",")]
            elif key == "Style" and fmt_styles:
                parts = val.split(",", len(fmt_styles) - 1)
                st = dict(zip(fmt_styles, (p.strip() for p in parts), strict=False))
                styles[st.get("Name", "")] = st
        elif section == "[events]":
            if key == "Format":
                fmt_events = [f.strip() for f in val.split(",")]
            elif key == "Dialogue" and fmt_events:
                parts = val.split(",", len(fmt_events) - 1)
                ev = dict(zip(fmt_events, parts, strict=False))
                events.append({"layer": int(ev.get("Layer", "0") or 0), "start": t2s(ev["Start"]),
                               "end": t2s(ev["End"]), "style": ev.get("Style", "").strip(),
                               "text": ev.get("Text", ""), "raw": line})
    return {"info": info, "styles": styles, "events": events}


def plain(ev_text: str) -> str:
    """Texto visible de un evento (sin etiquetas ni dibujos)."""
    if re.search(r"\\p[1-9]", ev_text):
        return ""
    return re.sub(r"\s+", " ", _TAGS.sub("", ev_text).replace("\\N", " ").replace("\\n", " ")).strip()


def _tag(ev_text: str, name: str) -> str | None:
    """Último valor numérico de una etiqueta de override (\\fs105, \\an5). `fs` no confunde \\fscx/\\fscy."""
    found = re.findall(rf"\\{name}(\d+(?:\.\d+)?)(?![\w])", ev_text)
    return found[-1] if found else None


def _box(ev: dict[str, Any], styles: dict[str, dict[str, str]], play: tuple[float, float]) -> tuple | None:
    """Caja aproximada del texto (x0, y0, x1, y1) en coordenadas de PlayRes; None si no tiene texto."""
    txt = plain(ev["text"])
    if not txt:
        return None
    st = styles.get(ev["style"], {})
    fs = float(_tag(ev["text"], "fs") or st.get("Fontsize", 40) or 40)
    lines = [ln for ln in re.split(r"\\N|\\n", _TAGS.sub("", ev["text"])) if ln.strip()] or [txt]
    w = max(len(ln.strip()) for ln in lines) * fs * CHAR_W
    h = len(lines) * fs * 1.15
    an = int(_tag(ev["text"], "an") or st.get("Alignment", 2) or 2)
    pos = re.search(r"\\(?:pos|move)\(\s*([-\d.]+)\s*,\s*([-\d.]+)", ev["text"])
    if pos:
        x, y = float(pos.group(1)), float(pos.group(2))
    else:                                     # sin \pos: márgenes del estilo
        mv, ml, mr = (float(st.get(k, 0) or 0) for k in ("MarginV", "MarginL", "MarginR"))
        x = ml if an in (1, 4, 7) else play[0] - mr if an in (3, 6, 9) else play[0] / 2
        y = play[1] - mv if an in (1, 2, 3) else mv if an in (7, 8, 9) else play[1] / 2
    x0 = x if an in (1, 4, 7) else x - w if an in (3, 6, 9) else x - w / 2
    y0 = y - h if an in (1, 2, 3) else y if an in (7, 8, 9) else y - h / 2
    return x0, y0, x0 + w, y0 + h


@lru_cache
def installed_fonts() -> frozenset[str]:
    """Familias que fontconfig conoce (minúsculas). Vacío si no hay fc-list (no se puede comprobar)."""
    try:
        out = subprocess.run(["fc-list", ":", "family", "style"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return frozenset()
    fams: set[str] = set()
    for line in out.splitlines():
        fam, _, style = line.partition(":")
        for f in fam.split(","):
            fams.add(f.strip().lower())
            for s in style.replace("style=", "").split(","):
                if s.strip():
                    fams.add(f"{f.strip()} {s.strip()}".lower())
    return frozenset(fams)


def fonts_used(doc: dict[str, Any]) -> set[str]:
    used = {st.get("Fontname", "").strip() for st in doc["styles"].values()}
    for ev in doc["events"]:
        used |= {f.strip() for f in re.findall(r"\\fn([^\\}]+)", ev["text"])}
    return {u for u in used if u}


def lint(text: str, spec: dict[str, Any], *, base_duration: float | None = None, spoken_cta: str = "",
         fonts: frozenset[str] | None = None, fontsdir: Path | None = None,
         subtitle_style: str = "") -> dict[str, Any]:
    """Qué incumple un overlay ASS para una plataforma. problems = lo que hay que arreglar; warnings = revisar."""
    from studio.orchestrator.guardrails import cta_mismatch
    from studio.platforms import safe_zone_px

    doc = parse(text)
    problems: list[str] = []
    warnings: list[str] = []
    W, H = spec["resolution"]
    px, py = float(doc["info"].get("PlayResX", 0) or 0), float(doc["info"].get("PlayResY", 0) or 0)
    if not (px and py):
        problems.append("sin PlayResX/PlayResY: libass usaría 384x288 y todo saldría mal colocado")
        px, py = W, H
    elif abs(px / py - W / H) > 0.01:
        problems.append(f"PlayRes {px:g}x{py:g} no tiene el aspecto de la plataforma ({W}x{H})")
    k = W / px
    zone = safe_zone_px(spec)
    top, bottom, right = zone.get("top_px", 0), zone.get("bottom_px", 0), zone.get("right_px", 0)
    hits: dict[str, list[str]] = {"bottom": [], "top": [], "right": []}
    texts: list[tuple[float, str, str]] = []      # (inicio, texto, estilo)
    for ev in doc["events"]:
        box = _box(ev, doc["styles"], (px, py))
        if not box:
            continue
        x0, y0, x1, y1 = (v * k for v in box)
        label = f"{ev['start']:.2f}s «{plain(ev['text'])[:28]}»"
        if bottom and y1 > H - bottom:
            hits["bottom"].append(label)
        if top and y0 < top:
            hits["top"].append(label)
        if right and x1 > W - right and y1 > top and y0 < H - bottom:
            hits["right"].append(label)
        texts.append((ev["start"], plain(ev["text"]), ev["style"]))
    names = {"bottom": f"franja inferior ({bottom}px: descripción, música y CTA de la app)",
             "top": f"franja superior ({top}px: cabecera de la app)",
             "right": f"columna derecha ({right}px: botones de interacción)"}
    for zone_name, labels in hits.items():
        if labels:
            problems.append(f"{len(labels)} rótulos de texto en la {names[zone_name]}, p. ej. "
                            + ", ".join(labels[:3]))
    avail = installed_fonts() if fonts is None else fonts
    files = {f.stem.lower().replace("-", " ") for f in (fontsdir.glob("*.[ot]tf") if fontsdir else [])}
    if avail or files:
        missing = sorted(f for f in fonts_used(doc)
                         if f.lower() not in avail and not any(f.lower().replace(" ", "") in x.replace(" ", "")
                                                               for x in files))
        if missing:
            problems.append(f"fuentes no instaladas ({', '.join(missing)}): libass las sustituye por otra")
    else:
        warnings.append("no se pudo comprobar qué fuentes hay instaladas (sin fc-list)")
    if base_duration is not None:
        late = [ev for ev in doc["events"] if ev["end"] > base_duration + 0.05]
        if late:
            problems.append(f"{len(late)} eventos acaban después de la base ({base_duration:.2f}s), "
                            f"el último a {max(e['end'] for e in late):.2f}s")
    # El estilo que lleva la mayoría del texto es el subtítulo (lo dicho): el CTA se busca en los rótulos
    counts: dict[str, int] = {}
    for _, _, st in texts:
        counts[st] = counts.get(st, 0) + 1
    sub_style = subtitle_style or (max(counts, key=lambda s: counts[s])
                                   if counts and max(counts.values()) >= 0.4 * len(texts) else "")
    if spoken_cta:
        ctas = sorted({t for _, t, st in texts if st != sub_style and CTA_HINT.search(t) and len(t.split()) >= 2})
        written = [t for t in ctas if cta_mismatch(t, spoken_cta)]
        if written and len(written) == len(ctas):
            problems.append(f"el CTA rotulado («{written[-1]}») no dice lo mismo que el hablado («{spoken_cta}»)")
    variants: dict[str, set[str]] = {}
    for _, t, _ in texts:                     # «HOME LAB» y «HOMELAB» en el mismo vídeo
        for m in re.findall(r"\b[A-ZÁÉÍÓÚÑ]{2,}(?: [A-ZÁÉÍÓÚÑ]{2,})?\b", t):
            variants.setdefault(m.replace(" ", "").lower(), set()).add(m)
    mixed = sorted(" / ".join(sorted(v)) for v in variants.values() if len(v) > 1)
    if mixed:
        warnings.append("misma palabra escrita de varias formas: " + "; ".join(mixed[:5]))
    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "stats": {"play_res": [px, py], "events": len(doc["events"]), "text_events": len(texts),
                      "subtitle_style": sub_style,
                      "fonts": sorted(fonts_used(doc)),
                      "end_s": round(max((e["end"] for e in doc["events"]), default=0), 2)}}


def lint_overlays(store: Any, master_path: str, branch: str, spec: dict[str, Any], workdir: Path,
                  base_duration: float | None = None) -> list[str]:
    """Problemas de los overlays ASS de un master (los de su receta, master_vN.recipe.json). Vacío = nada que
    revisar. El CTA hablado sale de semantics.json junto a la transcripción del entregable, si existe."""
    import json

    from studio.medallion.layers import layer_of
    from studio.models import AssetRef
    from studio.publish import recipe_path

    rp = recipe_path(master_path)
    if not store.exists(rp, branch):
        return []
    recipe = json.loads(store.get_file(AssetRef(layer=layer_of(rp), path=rp, branch=branch),
                                       workdir / "recipe.json").read_text(encoding="utf-8"))
    out: list[str] = []
    for n, o in enumerate(recipe.get("overlays") or []):
        if not str(o.get("path", "")).lower().endswith(".ass"):
            continue
        f = store.get_file(AssetRef(layer=layer_of(o["path"]), path=o["path"], branch=branch), workdir / f"o{n}.ass")
        r = lint(f.read_text(encoding="utf-8-sig"), spec,
                 base_duration=(base_duration - float(o.get("start", 0))) if base_duration else None)
        out += [f"{o['path']}: {p}" for p in r["problems"]]
    return out


def shift(text: str, offset_s: float) -> str:
    """Desplaza todos los eventos `offset_s` segundos (un overlay ASS que empieza más tarde en la base)."""
    if not offset_s:
        return text
    out = []
    for line in text.splitlines():
        if line.startswith("Dialogue:"):
            head, _, rest = line.partition(":")
            parts = rest.split(",", 9)
            if len(parts) >= 3:
                parts[1] = s2t(t2s(parts[1]) + offset_s)
                parts[2] = s2t(t2s(parts[2]) + offset_s)
                line = f"{head}:{','.join(parts)}"
        out.append(line)
    return "\n".join(out) + "\n"


def ffmpeg_filter(path: Path, fontsdir: Path | None = None) -> str:
    """Filtro ffmpeg para quemar el ASS (libass) a la resolución del vídeo."""
    def esc(p: Path) -> str:
        return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "")
    return f"ass=filename='{esc(path)}'" + (f":fontsdir='{esc(fontsdir)}'" if fontsdir else "")
