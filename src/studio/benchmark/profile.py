"""De medidas + fotogramas a una ficha de estilo (ADR-0012).

- `contact_sheets`: los fotogramas clave en hojas de 3x3 con su tiempo (menos imágenes para el modelo).
- `prompt`: lo que lee el modelo (medidas resumidas, transcript.md, rutas de las hojas).
- `style_doc` / `style_md`: medidas + lectura -> style.json y STYLE.md. Las cifras salen SIEMPRE de las medidas.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

PER_SHEET = 9


def contact_sheets(video: Path, times: list[float], out_dir: Path, width: int = 256) -> list[Path]:
    from PIL import Image, ImageDraw

    from studio.benchmark.measure import frame_at

    out_dir.mkdir(parents=True, exist_ok=True)
    tiles = [(t, f) for t in times if (f := frame_at(video, t, width)) is not None]
    sheets = []
    for n in range(0, len(tiles), PER_SHEET):
        chunk = tiles[n:n + PER_SHEET]
        h = chunk[0][1].shape[0]
        sheet = Image.new("RGB", (width * 3, h * ((len(chunk) + 2) // 3)), "black")
        for i, (t, f) in enumerate(chunk):
            im = Image.fromarray(f)
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0, 70, 22), fill=(0, 0, 0))
            d.text((4, 4), f"{t:.1f}s", fill=(255, 210, 60))
            sheet.paste(im, ((i % 3) * width, (i // 3) * h))
        p = out_dir / f"sheet_{n // PER_SHEET + 1:02d}.jpg"
        sheet.save(p, quality=85)
        sheets.append(p)
    return sheets


def _brief_measures(m: dict[str, Any]) -> str:
    r, s, t, mv, tr, c, a = (m.get(k) or {} for k in ("rhythm", "speech", "text", "motion", "transitions", "color",
                                                       "audio"))
    sub, tit = t.get("subtitles") or {}, t.get("titles") or {}
    lines = [
        f"- Formato: {m.get('format', {}).get('width')}x{m.get('format', {}).get('height')} a "
        f"{m.get('format', {}).get('fps', 0):.0f} fps, {m.get('format', {}).get('duration', 0):.1f} s",
        f"- Ritmo: {r.get('shots')} planos, ASL {r.get('asl_s')} s (mediana {r.get('median_shot_s')} s), "
        f"{r.get('cuts_per_min')} cortes/min, {r.get('hook_cuts')} cortes en los 3 primeros s",
        f"- Habla: {s.get('wpm')} palabras/min, muletillas {s.get('filler_ratio')}, primera palabra a "
        f"{s.get('first_word_s')} s; hook dicho: «{s.get('hook_text', '')}»",
        f"- Subtítulos: {sub.get('count', 0)} golpes, banda {sub.get('band_y')} del alto, "
        f"altura {sub.get('text_height')}, mayúsculas {sub.get('uppercase')}, {sub.get('words_per_hit')} "
        f"palabras/golpe, sincronía {sub.get('word_sync')}, colores {sub.get('colors')}",
        f"- Rótulos: {tit.get('count', 0)}, banda {tit.get('band_y')}; ejemplos {tit.get('examples', [])[:6]}",
        f"- Movimiento: {mv.get('punch_ins')} punch-ins ({mv.get('punch_ins_per_min')}/min, escala media "
        f"{mv.get('mean_punch_scale')}), {mv.get('slow_zoom_shots')} planos con zoom lento",
        f"- Transiciones: {tr.get('share')}",
        f"- Color: paleta {[p['hex'] for p in c.get('palette', [])][:6]}, luma {c.get('luma_mean')}, "
        f"saturación {c.get('saturation_mean')}",
        f"- Audio: música {a.get('music_bed')} ({a.get('bed_under_voice_db')} dB bajo la voz), SFX en "
        f"{a.get('sfx_on_cuts_ratio')} de los cortes",
    ]
    return "\n".join(lines)


def prompt(m: dict[str, Any], transcript_md: str, sheets: list[Path], note: str = "") -> str:
    return (
        "Eres analista de estilo de vídeo corto. Lee las hojas de fotogramas (Read sobre cada ruta; cada fotograma "
        "lleva su segundo) y describe la línea de diseño y la línea gráfica de este vídeo de referencia para "
        "poder replicar su ESTILO (no su contenido).\n"
        "Las cifras ya están MEDIDAS (abajo): no las repitas ni las contradigas; tu trabajo es lo que no se mide: "
        "tono, energía, tipos de elementos gráficos y dónde van, clase de fuente, animación y resaltado de los "
        "subtítulos, intención de las transiciones, patrón del hook, estructura por beats, qué copiar y qué no.\n\n"
        f"## Medidas\n{_brief_measures(m)}\n\n"
        + (f"## Nota de quien lo sube\n{note}\n\n" if note else "")
        + "## Hojas de fotogramas\n" + "\n".join(f"- {p}" for p in sheets)
        + f"\n\n## Transcripción\n{transcript_md[:6000]}")


def style_doc(ref_id: str, m: dict[str, Any], profile: dict[str, Any], sheets: list[str]) -> dict[str, Any]:
    return {"ref_id": ref_id, "measured": m, "interpreted": profile, "sheets": sheets}


def style_md(doc: dict[str, Any]) -> str:
    m, p = doc["measured"], doc.get("interpreted") or {}
    if not doc.get("interpreted"):          # solo medido: la lectura de diseño aún no está
        return "\n".join([f"# Estilo de referencia · {doc['ref_id']}", "",
                          "(Solo lo medido: la lectura de la línea gráfica aún no está.)", "",
                          "## Medido", _brief_measures(m), ""])
    els = "\n".join(f"- **{e['kind']}** ({e.get('position')}, {e.get('frequency')}): {e['description']}"
                    for e in p.get("graphic_elements", [])) or "- (sin elementos gráficos detectados)"
    return "\n".join([
        f"# Estilo de referencia · {doc['ref_id']}", "", p.get("summary", ""), "",
        f"**Tono:** {p.get('tone', '')} · **Energía:** {p.get('energy', '')} · "
        f"**Fuente:** {p.get('font_class', '')}", "",
        "## Medido", _brief_measures(m), "",
        "## Línea gráfica (interpretado)", els, "",
        f"**Subtítulos:** animación {p.get('caption_animation')}, fondo {p.get('caption_background')}, "
        f"resaltado: {p.get('caption_highlight', '')}", "",
        f"**Transiciones:** {p.get('transitions_notes', '')}", "",
        f"**Hook:** {p.get('hook_pattern', '')}", "",
        "## Estructura", *[f"{i}. {b}" for i, b in enumerate(p.get("structure", []), start=1)], "",
        "## Qué copiar", *[f"- {x}" for x in p.get("moves_to_steal", [])], "",
        "## Qué no", *[f"- {x}" for x in p.get("avoid", [])], ""])
