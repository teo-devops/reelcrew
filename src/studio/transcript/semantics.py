"""Capa semántica de una transcripción (ADR-0011): un LLM la propone, el código la valida.

Un solo análisis por transcripción (cacheado por el hash de sentences.json) que usan todos: el grafismo (colores
de términos, pastillas por capítulo, grafía canónica), el copy (CTA hablado), la dirección creativa (ganchos).
El modelo propone; `validate` se queda solo con lo que está en lo dicho y ajusta tiempos a límites de frase
(regla 3: nada inventado ni medido a ojo).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from studio.models import CHAPTER_ICONS, Chapter, SpokenCTA, TranscriptSemantics
from studio.transcript.view import norm

MAX_HEADLINE_WORDS = 4
MIN_CHAPTER_S = 1.5


def sentences_hash(sents: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(sents, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _said(sents: dict[str, Any]) -> str:
    """Todo lo dicho, normalizado y con espacios a los lados (para buscar frases completas)."""
    return " " + " ".join(norm(w["w"]) for s in sents["sentences"] for w in s["words"]) + " "


def _found(phrase: str, said: str) -> bool:
    p = " ".join(norm(t) for t in phrase.split() if norm(t))
    return bool(p) and f" {p} " in said


def _snap(t: float, sents: list[dict[str, Any]], edge: str) -> float:
    """Inicio -> inicio de la frase que lo contiene (o la siguiente); fin -> fin de la frase que lo contiene."""
    if edge == "start":
        hit = next((s for s in sents if s["end"] > t), sents[-1])
        return hit["start"]
    hit = next((s for s in reversed(sents) if s["start"] < t), sents[0])
    return hit["end"]


def validate(raw: TranscriptSemantics, sents: dict[str, Any]) -> tuple[TranscriptSemantics, list[str]]:
    """Se queda con lo que se sostiene en la transcripción. Devuelve (semántica válida, lo descartado y por qué)."""
    dropped: list[str] = []
    said = _said(sents)
    ss = sents["sentences"]
    duration = float(sents.get("duration") or (ss[-1]["end"] if ss else 0))
    ids = {s["id"] for s in ss}

    terms = []
    for t in raw.terms:
        if _found(t.text, said):
            terms.append(t.model_copy(update={"canonical": t.canonical or t.text}))
        else:
            dropped.append(f"término «{t.text}»: no se dice")
    entities = []
    for e in raw.entities:
        variants = [v for v in e.variants if _found(v, said) and norm(v) != norm(e.canonical)]
        if variants or _found(e.canonical, said):
            entities.append(e.model_copy(update={"variants": variants}))
        else:
            dropped.append(f"entidad «{e.canonical}»: no aparece")

    chapters: list[Chapter] = []
    for c in sorted(raw.chapters, key=lambda c: c.start):
        if not ss:
            break
        start = _snap(max(0.0, min(c.start, duration)), ss, "start")
        end = _snap(max(start, min(c.end, duration)), ss, "end")
        if chapters and start < chapters[-1].end:         # sin solapes: el anterior acaba donde empieza este
            chapters[-1] = chapters[-1].model_copy(update={"end": start})
        if end - start < MIN_CHAPTER_S:
            dropped.append(f"capítulo «{c.headline}»: dura menos de {MIN_CHAPTER_S} s")
            continue
        words = c.headline.split()
        icon = c.icon if c.icon in CHAPTER_ICONS else "none"
        chapters.append(c.model_copy(update={"start": start, "end": end,
                                             "headline": " ".join(words[:MAX_HEADLINE_WORDS]), "icon": icon}))
    chapters = [c for c in chapters if c.end - c.start >= MIN_CHAPTER_S]

    hooks = [h for h in raw.hook_candidates if h.sentence_id in ids]
    dropped += [f"gancho {h.sentence_id}: no existe" for h in raw.hook_candidates if h.sentence_id not in ids]

    cta = None
    if raw.cta and _found(raw.cta.text, said):
        target = " ".join(norm(t) for t in raw.cta.text.split())
        hit = next((s for s in ss if target.split()[0] in [norm(w["w"]) for w in s["words"]]
                    and target in " ".join(norm(w["w"]) for w in s["words"])), None)
        cta = SpokenCTA(text=raw.cta.text, start=hit["start"] if hit else raw.cta.start)
    elif raw.cta:
        dropped.append(f"CTA «{raw.cta.text}»: no se dice tal cual")
    return TranscriptSemantics(summary=raw.summary, chapters=chapters, terms=terms, entities=entities,
                               hook_candidates=hooks, cta=cta), dropped


def prompt(transcript_md: str, vocabulary: list[str]) -> str:
    return (
        "Analiza esta transcripción de un vídeo vertical para redes y devuelve su estructura. Reglas:\n"
        "- chapters: los bloques temáticos en orden (3-10), con start/end en segundos de la transcripción, "
        f"headline de 1-{MAX_HEADLINE_WORDS} palabras en mayúsculas (el rótulo que verá el público), detail opcional "
        f"de ≤5 palabras e icon de esta lista: {', '.join(CHAPTER_ICONS)}.\n"
        "- terms: palabras o expresiones a destacar, COPIADAS TAL CUAL se dicen (si no aparecen se descartan): "
        "tech = conceptos técnicos, productos, marcas; slang = jerga o expresiones locales; emphasis = valoración "
        "o intensidad; negative / positive = juicio claro. canonical = cómo se escriben bien.\n"
        "- entities: nombres propios con su grafía canónica y las variantes con que aparecen mal escritos.\n"
        "- hook_candidates: ids de frase (sNNN) que funcionarían como gancho en los 3 primeros segundos, y por qué.\n"
        "- cta: la llamada a la acción hablada, copiada tal cual (o null si no hay).\n"
        "- summary: una frase.\n"
        + (f"Vocabulario de la marca (grafías correctas): {', '.join(vocabulary)}\n" if vocabulary else "")
        + "\n" + transcript_md)


def canonicalize(words: list[dict[str, Any]], entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Grafía canónica en las palabras del plan ({s, e, w}): una variante de una palabra («homelab», «raspberri»)
    pasa a la forma canónica conservando la puntuación pegada. Las variantes de varias palabras no se tocan aquí
    (ya cuentan como término)."""
    fix = {norm(v): e["canonical"] for e in entities for v in e.get("variants", []) if len(v.split()) == 1}
    out = []
    for w in words:
        core = w["w"].rstrip(".,;:!?…")
        tail = w["w"][len(core):]
        hit = fix.get(norm(core))
        out.append({**w, "w": hit + tail} if hit else w)
    return out


def plan_terms(sem: dict[str, Any]) -> dict[str, list[str]]:
    """Términos de la semántica por clase, en minúsculas, para el resaltado de subtítulos y paneles."""
    out: dict[str, list[str]] = {}
    for t in sem.get("terms", []):
        out.setdefault(t["cls"], []).append((t.get("canonical") or t["text"]).lower())
    return out
