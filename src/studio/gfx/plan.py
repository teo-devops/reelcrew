"""Plan de overlay = plantilla + parámetros resueltos + timeline (segmentos, cues, golpes).
Puro: sin I/O de medallón, para que lo usen el MCP, los tests y los workers por igual."""

from __future__ import annotations

from typing import Any

from studio.gfx.cues import build_plan, to_srt
from studio.gfx.templates import list_overlay_templates, resolve_params
from studio.gfx.transcript import apply_glossary, words_from_transcript


def make_plan(template: str, params: dict[str, Any] | None, transcript: dict[str, Any],
              duration_s: float | None = None, fps: int = 30, sources: dict[str, str] | None = None,
              semantics: dict[str, Any] | None = None) -> dict[str, Any]:
    """`semantics` (semantics.json, ADR-0011): sus términos se suman a los resaltados (tech → keywords,
    slang → colombian; `use_semantics: false` en params lo desactiva), sus entidades fijan la grafía y sus
    capítulos viajan en el plan para los motores que pintan pastillas."""
    tpl = list_overlay_templates().get(template)
    if tpl is None:
        raise KeyError(f"Plantilla de grafismo desconocida '{template}'. "
                       f"Disponibles: {sorted(list_overlay_templates())}")
    p = resolve_params(template, params)
    use_sem = bool(semantics) and p.get("use_semantics", True) is not False
    if use_sem:
        from studio.transcript.semantics import plan_terms

        terms = plan_terms(semantics or {})
        for key, classes in (("keywords", ("tech",)), ("colombian", ("slang",))):
            extra = [t for c in classes for t in terms.get(c, [])]
            p[key] = list(dict.fromkeys([*(p.get(key) or []), *extra]))
    duration = float(duration_s or transcript.get("duration") or 0)
    if duration <= 0:
        raise ValueError("Falta la duración de la base (duration_s) y la transcripción no la trae")
    words = words_from_transcript(transcript)
    if use_sem:
        from studio.transcript.semantics import canonicalize

        words = canonicalize(words, (semantics or {}).get("entities", []))
    words = apply_glossary(words, p.get("glossary", {}))
    if not words:
        raise ValueError("La transcripción no tiene palabras con tiempos")
    timeline = build_plan(p, words, duration)
    plan = {"engine": tpl["engine"], "template": template, "fps": fps, "params": p, "timeline": timeline,
            "sources": sources or {}}
    if use_sem:
        plan["chapters"] = list((semantics or {}).get("chapters", []))
        plan["terms"] = list((semantics or {}).get("terms", []))
        plan["cta"] = (semantics or {}).get("cta")
    return plan


def summary(plan: dict[str, Any]) -> dict[str, Any]:
    tl = plan["timeline"]
    return {"template": plan["template"], "engine": plan["engine"], "duration_s": round(tl["duration"], 2),
            "segments": {k: [round(a, 2), round(b, 2)] for k, (a, b) in tl["segs"].items()},
            "cues": {k: round(v[0], 2) for k, v in sorted(tl["cues"].items(), key=lambda kv: kv[1][0])},
            "subtitle_chunks": len(tl["chunks"])}


def srt(plan: dict[str, Any]) -> str:
    return to_srt(plan["timeline"])
