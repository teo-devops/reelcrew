"""Palabras con tiempos desde la transcripción de silver + glosario de correcciones.

Formatos aceptados:
  - silver `transcript.json` (faster-whisper, skill silver-enrichment): segments[].words[] {start,end,word}
  - whisper.cpp `-ojf` con DTW: transcription[].tokens[] {text, t_dtw}
"""

from __future__ import annotations

from typing import Any

DTW_LAG_S = 0.18   # whisper.cpp DTW marca ~180 ms tarde respecto al ataque real de la palabra


def words_from_transcript(data: dict[str, Any]) -> list[dict[str, Any]]:
    if "segments" in data:
        out = [{"s": float(w["start"]), "e": float(w["end"]), "w": str(w["word"]).strip()}
               for seg in data["segments"] for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]
        return out
    if "transcription" in data:
        raw: list[list[Any]] = []
        for seg in data["transcription"]:
            for tk in seg.get("tokens", []):
                txt = tk.get("text", "")
                if txt.startswith("[_") or tk.get("t_dtw", -1) < 0:
                    continue
                t = tk["t_dtw"] / 100 - DTW_LAG_S
                if txt.startswith(" ") or not raw:
                    raw.append([t, t, txt.strip()])
                else:
                    raw[-1][2] += txt
                raw[-1][1] = t
        for i, w in enumerate(raw):
            nxt = raw[i + 1][0] if i + 1 < len(raw) else w[1] + 0.4
            w[1] = min(nxt, max(w[1] + 0.12, w[0] + 0.15))
        return [{"s": max(0.0, w[0]), "e": w[1], "w": w[2]} for w in raw if w[2] and not w[2].startswith("[")]
    raise ValueError("Transcripción en formato desconocido (se espera segments[].words[] o transcription[])")


def apply_glossary(ws: list[dict[str, Any]], glossary: dict[str, Any]) -> list[dict[str, Any]]:
    """fixes {palabra: corrección} · seq_fixes [{match:[...], replace:[... | null]}] ·
    cond_fixes [{word, after?, before?, replace}]"""
    out: list[dict[str, Any]] = []
    seqs = glossary.get("seq_fixes", [])
    i = 0
    while i < len(ws):
        hit = next((sf for sf in seqs if [x["w"] for x in ws[i:i + len(sf["match"])]] == sf["match"]), None)
        if hit:
            for k, r in enumerate(hit["replace"]):
                out.append({**ws[i + k], "w": r if r is not None else ws[i + k]["w"]})
            i += len(hit["match"])
            continue
        w = dict(ws[i])
        t = w["w"]
        for cf in glossary.get("cond_fixes", []):
            if t == cf["word"] and cf.get("after", 0) <= w["s"] < cf.get("before", 1e9):
                t = cf["replace"]
                break
        else:
            t = glossary.get("fixes", {}).get(t, t)
        w["w"] = t
        out.append(w)
        i += 1
    return out
