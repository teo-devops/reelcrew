"""Plan de un overlay: segmentos (gancho, bloques 1/3-3/3, cierre), cues por palabra y golpes de
subtítulo. Es un dato versionado en silver (`gfx/plan_v{n}.json`), como el OTIO del montaje.

params (de la plantilla, ver workflows/reelkit/<plantilla>/manifest.yaml):
  blocks  [{key, label, start: {word, after}}]          3 bloques
  cues    {nombre: {word, after?, offset?} | {at: "close", offset}}
  keywords / colombian / glue                            resaltados y frases que no se parten
  close_after_last_word                                  segundos tras la última palabra
"""
# ruff: noqa: E701, E702, E501, E731
from __future__ import annotations

import re
from typing import Any

FUNC = {"que", "el", "la", "los", "las", "de", "y", "a", "con", "en", "un", "una", "al", "se", "le", "lo",
        "para", "por", "me", "tu", "tú", "ese", "esa", "sin", "como", "donde", "del", "son", "no", "porque"}


def tag(text: str, pj: dict) -> str:
    low = text.lower(); spans = []
    for lst, k in ((pj.get("keywords", []), "k"), (pj.get("colombian", []), "c")):
        for term in sorted(lst, key=len, reverse=True):
            for m in re.finditer(r"(?<![\wáéíóúñ])" + re.escape(term.lower()) + r"(?![\wáéíóúñ])", low):
                if not any(a < m.end() and m.start() < b for a, b, _ in spans):
                    spans.append((m.start(), m.end(), k))
    for a, b, k in sorted(spans, reverse=True):
        text = text[:a] + f"[{k}:" + text[a:b] + "]" + text[b:]
    return text


def chunk(ws: list[dict], pj: dict) -> list[list[dict]]:
    """golpes de 2-4 palabras; corta en puntuación/pausas; nunca dentro de una frase técnica ni tras palabra funcional."""
    phrases = [p.lower().split() for p in pj.get("keywords", []) + pj.get("colombian", []) + pj.get("glue", []) if " " in p]
    toks = [re.sub(r"[^\wáéíóúñü.]", "", w["w"].lower()) for w in ws]
    glue = [False] * len(ws)
    for i in range(len(ws)):
        for ph in phrases:
            if [t.rstrip(".") for t in toks[i:i + len(ph)]] == ph:
                for k in range(i, i + len(ph) - 1): glue[k] = True
        if " " in ws[i]["w"]: glue[i] = True
    hard = [bool(re.search(r"[,.:;?!]$", w["w"])) or (i + 1 < len(ws) and ws[i + 1]["s"] - w["e"] > 0.45)
            for i, w in enumerate(ws)]
    # cortes del montaje (s): un golpe nunca junta palabras de dos planos ("para | Sígueme")
    for c in sorted(float(x) for x in pj.get("cuts", []) or []):
        for i in range(len(ws) - 1):
            if ws[i]["s"] < c <= ws[i + 1]["s"] + 0.04:
                hard[i] = True
                break
    ok = lambda j: not glue[j] and toks[j].rstrip(".") not in FUNC
    out, a = [], 0
    while a < len(ws):
        j = a
        while j < len(ws) - 1 and not hard[j] and j - a < 3: j += 1
        if not hard[j] and j < len(ws) - 1 and not ok(j):
            k = j
            while k > a and not ok(k): k -= 1
            if k > a: j = k
            else:
                while j < len(ws) - 1 and not ok(j) and j - a < 5 and not hard[j]: j += 1
        out.append(ws[a:j + 1]); a = j + 1
    return out


class CueError(ValueError):
    pass


def build_plan(params: dict[str, Any], words: list[dict[str, Any]], duration: float) -> dict[str, Any]:
    """Segmentos + cues + golpes a partir de palabras ya corregidas (transcript.apply_glossary)."""
    ws = words

    def find(word: str, after: float = 0.0) -> float:
        for w in ws:
            if w["w"] == word and w["s"] >= after:
                return w["s"]
        raise CueError(f"no encuentro la palabra «{word}» después de {after}s: revisa el glosario o el cue")

    tb = [find(b["start"]["word"], b["start"].get("after", 0)) for b in params["blocks"]]
    if tb != sorted(tb):
        raise CueError(f"los bloques no están en orden temporal: {tb}")
    t_close = min(duration, ws[-1]["e"] + params.get("close_after_last_word", 0.05))
    segs: dict[str, list[float]] = {"hook": [0.0, tb[0]]}
    for i, b in enumerate(params["blocks"]):
        segs[b["key"]] = [tb[i], tb[i + 1] if i + 1 < len(tb) else t_close]
    segs["close"] = [t_close, duration]

    def seg_of(t: float) -> str:
        return next((k for k, (a, b) in segs.items() if a <= t < b), "close")

    chunks = []
    for g in chunk(ws, params):
        txt = " ".join(x["w"] for x in g)
        chunks.append({"seg": seg_of(g[0]["s"]), "text": tag(txt, params), "cue": None,
                       "start": g[0]["s"], "end": g[-1]["e"],
                       "words": [{"s": x["s"], "e": x["e"], "w": x["w"]} for x in g]})
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1]["start"] if i + 1 < len(chunks) else c["end"] + 0.6
        c["show"] = max(0.0, c["start"] - 0.05)
        c["hide"] = min(nxt - 0.05, c["end"] + 0.45) if i + 1 < len(chunks) else c["end"] + 0.5
    cues: dict[str, list[float]] = {}
    for name, cd in params.get("cues", {}).items():
        base = t_close if cd.get("at") == "close" else find(cd["word"], cd.get("after", 0))
        t = base + cd.get("offset", 0.0)
        cues[name] = [t, t + 0.4]
    return {"duration": duration, "segs": segs, "cues": cues, "chunks": chunks}


TAG = re.compile(r"\[(k|c):([^\]]+)\]")


def plain(t: str) -> str:
    return TAG.sub(lambda m: m.group(2), t)


def to_srt(plan: dict[str, Any]) -> str:
    def ts(t: float) -> str:
        ms = int(round(max(0.0, t) * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "\n".join(f"{i + 1}\n{ts(c['show'])} --> {ts(c['hide'])}\n{plain(c['text'])}\n"
                     for i, c in enumerate(plan["chunks"]))
