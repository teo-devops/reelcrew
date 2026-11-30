"""La transcripción pensada para modelos (ADR-0011): frases con id, plano, pausas, muletillas y palabras dudosas.

`transcript.json` (faster-whisper, una entrada por palabra) es exacto pero ilegible para un LLM: miles de tiempos.
De él sale, de forma determinista:
  - `sentences.json`: frases con id estable (s001…), tiempos y palabras marcadas. Es el contrato para montar por
    frases (`edit_from_sentences`) y para la capa semántica.
  - `transcript.md`: una línea por frase. Es lo que leen los agentes en lugar del JSON.
Montar por ids (edición tipo transcript) quita al LLM lo que peor hace: calcular timecodes (regla 3).
"""

from __future__ import annotations

import re
from typing import Any

SENTENCE_GAP_S = 0.45      # una pausa así corta la frase aunque no haya puntuación
MAX_WORDS = 28             # frase larguísima sin puntuación: se parte en la siguiente coma o pausa
DOUBT_P = 0.5              # probabilidad de Whisper por debajo de la cual la palabra se marca como dudosa
MARKER_PAUSE_S = 0.25      # un marcador del discurso es muletilla solo si va aislado por pausas a ambos lados

# Sonidos de duda: siempre muletilla. Marcadores del discurso: solo si van aislados (pausa antes o después),
# porque «este», «pues», «like» o «so» también son palabras con significado.
HESITATIONS = {"eh", "ehh", "ehm", "em", "emm", "mm", "mmm", "hmm", "ah", "uh", "uhm", "um", "umm", "er", "erm"}
MARKERS = {"es": {"este", "pues", "bueno", "o sea", "osea", "digamos", "tipo", "o_sea"},
           "en": {"like", "so", "you know", "i mean", "well", "basically", "actually"}}
_PUNCT_END = re.compile(r"[.!?…]$")
_NORM = re.compile(r"[^\wáéíóúüñ' ]", re.IGNORECASE)


def norm(w: str) -> str:
    return _NORM.sub("", w.lower()).strip()


def _words(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for seg in transcript.get("segments", []):
        for w in seg.get("words") or []:
            txt = str(w.get("word", "")).strip()
            if txt:
                out.append({"s": round(float(w["start"]), 3), "e": round(float(w["end"]), 3), "w": txt,
                            **({"p": round(float(w["probability"]), 3)} if w.get("probability") is not None else {})})
    return out


def _mark(words: list[dict[str, Any]], language: str) -> None:
    """Marca muletillas (`filler`), repeticiones o falsos arranques (`repeat`) y palabras dudosas (`doubt`)."""
    markers = MARKERS.get(language[:2], set())
    toks = [norm(w["w"]) for w in words]
    for i, w in enumerate(words):
        gap_before = w["s"] - words[i - 1]["e"] if i else 1.0
        gap_after = words[i + 1]["s"] - w["e"] if i + 1 < len(words) else 1.0
        two = f"{toks[i]} {toks[i + 1]}" if i + 1 < len(words) else ""
        if toks[i] in HESITATIONS:
            w["filler"] = True
        elif (toks[i] in markers or two in markers) and min(gap_before, gap_after) >= MARKER_PAUSE_S:
            w["filler"] = True
            if two in markers:
                words[i + 1]["filler"] = True
        if w.get("p") is not None and w["p"] < DOUBT_P:
            w["doubt"] = True
    for n in (3, 2, 1):                     # «el el», «que vamos que vamos»: el primer intento sobra
        for i in range(len(words) - 2 * n + 1):
            a, b = toks[i:i + n], toks[i + n:i + 2 * n]
            if a == b and all(a) and not any(words[k].get("repeat") for k in range(i, i + 2 * n)):
                for k in range(i, i + n):
                    words[k]["repeat"] = True


def _shot(t: float, scenes: list[dict[str, Any]]) -> int | None:
    for i, sc in enumerate(scenes, start=1):
        if sc["start"] - 0.01 <= t < sc["end"]:
            return i
    return None


def sentences(transcript: dict[str, Any], scenes: dict[str, Any] | None = None) -> dict[str, Any]:
    """transcript.json (+ scenes.json) -> sentences.json. Ids estables mientras no cambie la transcripción."""
    words = _words(transcript)
    lang = str(transcript.get("language") or "es")
    _mark(words, lang)
    shots = list((scenes or {}).get("scenes") or [])
    groups: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for i, w in enumerate(words):
        cur.append(w)
        gap = words[i + 1]["s"] - w["e"] if i + 1 < len(words) else 99.0
        end = bool(_PUNCT_END.search(w["w"])) or gap > SENTENCE_GAP_S
        long_cut = len(cur) >= MAX_WORDS and (w["w"].endswith(",") or gap > 0.2)
        if end or long_cut:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    out = []
    prev_end = 0.0
    for n, g in enumerate(groups, start=1):
        start, end = g[0]["s"], g[-1]["e"]
        out.append({"id": f"s{n:03d}", "start": start, "end": end, "shot": _shot(start, shots),
                    "pause_before": round(max(0.0, start - prev_end), 2),
                    "text": " ".join(w["w"] for w in g), "words": g})
        prev_end = end
    return {"language": lang, "duration": transcript.get("duration"), "source": transcript.get("source", ""),
            "original": transcript.get("original", ""), "shots": len(shots), "sentences": out}


def _ts(t: float) -> str:
    return f"{t:.2f}"


def transcript_md(sents: dict[str, Any]) -> str:
    """Una línea por frase, para leerla un modelo o una persona:
    `s012 [12.30–15.10] (plano 3) texto… ⟨pausa 0.8 s⟩ {muletilla: eh} palabra(?)`"""
    lines = [f"# Transcripción · {sents.get('language', '')} · {float(sents.get('duration') or 0):.1f} s · "
             f"{sents.get('shots', 0)} planos",
             f"Fuente: `{sents.get('original') or sents.get('source', '')}`",
             "Leyenda: [inicio–fin] en segundos · (plano N) · ⟨pausa⟩ antes de la frase · palabra(?) = dudosa · "
             "{muletilla: …} y {repite: …} se pueden quitar al montar. Monta por ids con `edit_from_sentences`.",
             ""]
    for s in sents["sentences"]:
        parts = []
        for w in s["words"]:
            parts.append(w["w"] + ("(?)" if w.get("doubt") else ""))
        tags = []
        fill = [w["w"] for w in s["words"] if w.get("filler")]
        rep = [w["w"] for w in s["words"] if w.get("repeat")]
        if fill:
            tags.append("{muletilla: " + ", ".join(fill) + "}")
        if rep:
            tags.append("{repite: " + " ".join(rep) + "}")
        pause = f"⟨pausa {s['pause_before']:.1f} s⟩ " if s["pause_before"] >= 0.6 else ""
        shot = f"(plano {s['shot']}) " if s.get("shot") else ""
        lines.append(f"{s['id']} [{_ts(s['start'])}–{_ts(s['end'])}] {shot}{pause}{' '.join(parts)}"
                     + (" " + " ".join(tags) if tags else ""))
    return "\n".join(lines) + "\n"


def expand_ids(ids: list[str], available: list[str]) -> list[str]:
    """['s003-s006', 's009'] -> ['s003', 's004', 's005', 's006', 's009'] (en el orden pedido)."""
    out: list[str] = []
    for item in ids:
        if "-" in item:
            a, b = item.split("-", 1)
            if a not in available or b not in available:
                raise ValueError(f"Rango de frases desconocido: {item}")
            ia, ib = available.index(a), available.index(b)
            out += available[ia:ib + 1] if ia <= ib else []
        elif item in available:
            out.append(item)
        else:
            raise ValueError(f"Frase desconocida: {item} (hay {available[0]}…{available[-1]})")
    return out


def clips_for(sents: dict[str, Any], ids: list[str], *, trim_fillers: bool = True, max_pause_s: float = 0.3,
              pad_s: float = 0.08) -> list[dict[str, float]]:
    """Frases elegidas -> tramos de la fuente [{in_s, dur_s}]. Con `trim_fillers` se quitan muletillas y falsos
    arranques, y una pausa más larga que `max_pause_s` parte el tramo (la pausa no entra en el montaje)."""
    by_id = {s["id"]: s for s in sents["sentences"]}
    chosen = expand_ids(ids, list(by_id))
    spans: list[list[float]] = []          # [inicio, fin, límite izquierdo del margen, límite derecho]
    for sid in chosen:
        cur: list[float] | None = None
        lo = 0.0                            # el margen nunca entra en una palabra quitada
        for w in by_id[sid]["words"]:
            if trim_fillers and (w.get("filler") or w.get("repeat")):
                if cur:                     # una palabra que se quita cierra el tramo: no queda dentro
                    cur[3] = w["s"]
                    spans.append(cur)
                cur, lo = None, w["e"]
                continue
            if cur is not None and w["s"] - cur[1] <= max_pause_s:
                cur[1] = w["e"]
            else:
                if cur:
                    spans.append(cur)
                cur = [w["s"], w["e"], lo, float("inf")]
        if cur:
            spans.append(cur)
    out: list[dict[str, float]] = []
    for a, b, left, right in spans:
        a, b = max(0.0, left, a - pad_s), min(right, b + pad_s)
        last = out[-1] if out else None
        if last and last["in_s"] <= a <= last["in_s"] + last["dur_s"] + 0.01:   # contiguos y en orden: uno solo
            last["dur_s"] = round(max(last["in_s"] + last["dur_s"], b) - last["in_s"], 3)
            continue
        out.append({"in_s": round(a, 3), "dur_s": round(b - a, 3)})
    return out
