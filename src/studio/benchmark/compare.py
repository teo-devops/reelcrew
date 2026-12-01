"""Benchmark de varias referencias (ADR-0012): qué comparten y qué distingue a N vídeos (un creador, un
competidor, una tendencia). Determinista: estadística sobre las medidas y recuento de la lectura de diseño."""

from __future__ import annotations

import statistics
from typing import Any

# (sección, campo, etiqueta, unidad)
METRICS: list[tuple[str, str, str, str]] = [
    ("rhythm", "asl_s", "Duración media de plano", "s"),
    ("rhythm", "cuts_per_min", "Cortes por minuto", ""),
    ("rhythm", "hook_cuts", "Cortes en los 3 primeros s", ""),
    ("speech", "wpm", "Palabras por minuto", ""),
    ("speech", "first_word_s", "Primera palabra", "s"),
    ("text.subtitles", "band_y", "Banda del subtítulo (fracción del alto)", ""),
    ("text.subtitles", "text_height", "Altura del subtítulo (fracción del alto)", ""),
    ("text.subtitles", "words_per_hit", "Palabras por golpe", ""),
    ("text.subtitles", "uppercase", "Subtítulos en mayúsculas", ""),
    ("text.titles", "count", "Rótulos", ""),
    ("motion", "punch_ins_per_min", "Punch-ins por minuto", ""),
    ("transitions.share", "cut", "Proporción de cortes secos", ""),
    ("audio", "bed_under_voice_db", "Música bajo la voz", "dB"),
    ("format", "duration", "Duración", "s"),
]
SHARED_CV = 0.2          # coeficiente de variación por debajo del cual «lo comparten»


def _get(m: dict[str, Any], section: str, field: str) -> float | None:
    cur: Any = m
    for k in section.split("."):
        cur = (cur or {}).get(k) if isinstance(cur, dict) else None
    v = (cur or {}).get(field) if isinstance(cur, dict) else None
    if isinstance(v, bool):
        return float(v)
    return float(v) if isinstance(v, int | float) else None


def compare(styles: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """styles: {ref_id: style.json}. Devuelve tabla por medida, lo compartido y lo que distingue."""
    rows, shared, distinct = [], [], []
    for section, field, label, unit in METRICS:
        vals = {r: v for r, s in styles.items() if (v := _get(s.get("measured", {}), section, field)) is not None}
        if not vals:
            continue
        xs = list(vals.values())
        mean = statistics.mean(xs)
        sd = statistics.pstdev(xs) if len(xs) > 1 else 0.0
        cv = sd / abs(mean) if mean else (0.0 if sd == 0 else 1.0)
        row = {"metric": f"{section}.{field}", "label": label, "unit": unit, "values": vals,
               "mean": round(mean, 3), "min": round(min(xs), 3), "max": round(max(xs), 3), "cv": round(cv, 3)}
        rows.append(row)
        if len(xs) > 1:
            (shared if cv <= SHARED_CV else distinct).append(row)
    n = len(styles)
    kinds: dict[str, int] = {}
    for s in styles.values():
        for k in {e.get("kind") for e in (s.get("interpreted") or {}).get("graphic_elements", [])}:
            kinds[k] = kinds.get(k, 0) + 1
    common_elements = sorted(k for k, c in kinds.items() if n and c / n >= 0.7)
    anim: dict[str, int] = {}
    for s in styles.values():
        a = (s.get("interpreted") or {}).get("caption_animation")
        if a:
            anim[a] = anim.get(a, 0) + 1
    return {"references": sorted(styles), "metrics": rows, "shared": [r["metric"] for r in shared],
            "distinct": [r["metric"] for r in distinct], "common_graphic_elements": common_elements,
            "caption_animations": anim}


def benchmark_md(title: str, cmp: dict[str, Any]) -> str:
    def fmt(v: float, unit: str) -> str:
        return f"{v:g}{(' ' + unit) if unit else ''}"

    lines = [f"# Benchmark · {title}", "", f"Referencias: {', '.join(cmp['references'])}", "",
             "| Medida | Media | Rango | Dispersión |", "|---|---|---|---|"]
    for r in cmp["metrics"]:
        lines.append(f"| {r['label']} | {fmt(r['mean'], r['unit'])} | {fmt(r['min'], r['unit'])} – "
                     f"{fmt(r['max'], r['unit'])} | {r['cv']:.0%} |")
    label = {r["metric"]: r["label"] for r in cmp["metrics"]}
    shared = [f"- {label[m]}" for m in cmp["shared"]] or ["- (nada claro)"]
    distinct = [f"- {label[m]}" for m in cmp["distinct"]] or ["- (nada)"]
    lines += ["", "## Lo que comparten", *shared, "", "## Lo que les distingue", *distinct,
              "", f"**Elementos gráficos comunes:** {', '.join(cmp['common_graphic_elements']) or '—'}",
              f"**Animación de subtítulos:** {cmp['caption_animations'] or '—'}", ""]
    return "\n".join(lines)


def save_benchmark(store: Any, ref_ids: list[str], title: str) -> dict[str, Any]:
    """Compara referencias ya analizadas y deja benchmark.json + BENCHMARK.md en silver/_benchmarks/{slug}."""
    import re
    import tempfile
    from pathlib import Path

    from studio.benchmark.library import BRANCH, load_style

    styles = {r: s for r in ref_ids if (s := load_style(store, r))}
    missing = sorted(set(ref_ids) - set(styles))
    if len(styles) < 2:
        raise ValueError(f"Hacen falta al menos 2 referencias analizadas (sin analizar: {missing or '—'})")
    cmp = {**compare(styles), "title": title, "missing": missing}
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48] or "benchmark"
    base = f"silver/_benchmarks/{slug}"
    store.put_json(cmp, f"{base}/benchmark.json", BRANCH)
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "BENCHMARK.md"
        f.write_text(benchmark_md(title, cmp), encoding="utf-8")
        store.put_file(f, f"{base}/BENCHMARK.md", BRANCH, "other")
    store.commit(BRANCH, f"benchmark {slug}: {', '.join(sorted(styles))}", {"refs": ",".join(sorted(styles))})
    return {**cmp, "path": base}
