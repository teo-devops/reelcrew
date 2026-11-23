"""Preparación determinista del guion para síntesis (regla 3: medir y convertir con herramientas).

    normalize()     números, porcentajes, unidades y siglas -> palabras en español; léxico de la voz
    split_blocks()  bloques de <= ~30 s cortando siempre en final de frase

El LLM solo decide lo que exige criterio (puntuación, qué anglicismos respellear); lo mecánico va aquí.
"""

from __future__ import annotations

import re

from num2words import num2words
from pydantic import BaseModel

WORDS_PER_SECOND = 2.5          # ritmo medio de locución en español (~150 palabras/min)
MAX_BLOCK_SECONDS = 30.0        # más largo degrada ritmo y timbre en síntesis local
MIN_BLOCK_CHARS = 21            # el modelo falla con textos muy cortos: se unen al bloque vecino

UNITS = {
    "%": "por ciento", "€": "euros", "$": "dólares",
    "GB": "gigas", "MB": "megas", "TB": "teras", "km": "kilómetros", "kg": "kilos",
}
SPELL = {
    "A": "a", "B": "be", "C": "ce", "D": "de", "E": "e", "F": "efe", "G": "ge", "H": "hache", "I": "i",
    "J": "jota", "K": "ka", "L": "ele", "M": "eme", "N": "ene", "Ñ": "eñe", "O": "o", "P": "pe", "Q": "cu",
    "R": "erre", "S": "ese", "T": "te", "U": "u", "V": "uve", "W": "uve doble", "X": "equis",
    "Y": "i griega", "Z": "zeta",
}

_UNIT_RE = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
NUM_RE = re.compile(rf"(?<![\w.,])(?P<num>\d{{1,3}}(?:\.\d{{3}})+|\d+(?:,\d+)?)\s?(?P<unit>{_UNIT_RE})?(?![\w])")
ACRONYM_RE = re.compile(r"\b[A-ZÑ]{2,5}\b")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


class Block(BaseModel):
    index: int
    text: str
    words: int
    est_seconds: float


def _number(m: re.Match[str]) -> str:
    raw = m.group("num").replace(".", "")          # 1.200 -> 1200 (miles en español)
    if "," in raw:
        ent, dec = raw.split(",", 1)
        words = f"{num2words(int(ent), lang='es')} coma {num2words(int(dec), lang='es')}"
    else:
        words = num2words(int(raw), lang="es")
    unit = m.group("unit")
    return f"{words} {UNITS[unit]}" if unit else words


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    """Pronunciaciones de la voz. Va antes que las siglas: 'GPU' -> 'ge pe u' gana a la regla genérica."""
    for term in sorted(lexicon, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", lexicon[term], text)
    return text


def spell_acronyms(text: str) -> str:
    return ACRONYM_RE.sub(lambda m: " ".join(SPELL.get(c, c.lower()) for c in m.group(0)), text)


def normalize(text: str, lexicon: dict[str, str] | None = None) -> str:
    text = apply_lexicon(text, lexicon or {})
    text = NUM_RE.sub(_number, text)
    text = spell_acronyms(text)
    text = text.replace("…", ".").replace("...", ".")   # los puntos suspensivos confunden al alineador
    return re.sub(r"\s+", " ", text).strip()


def estimate_seconds(text: str) -> float:
    return round(len(text.split()) / WORDS_PER_SECOND, 1)


def split_blocks(text: str, max_seconds: float = MAX_BLOCK_SECONDS) -> list[Block]:
    sentences = [s.strip() for s in SENTENCE_RE.split(text) if s.strip()]
    max_words = max(int(max_seconds * WORDS_PER_SECOND), 1)
    groups: list[list[str]] = []
    count = 0
    for s in sentences:
        n = len(s.split())
        if groups and count + n <= max_words:
            groups[-1].append(s)
            count += n
        else:
            groups.append([s])
            count = n
    texts = [" ".join(g) for g in groups]
    merged: list[str] = []
    for t in texts:   # bloques demasiado cortos: al anterior (o al siguiente si es el primero)
        if merged and len(merged[-1]) < MIN_BLOCK_CHARS:
            merged[-1] = f"{merged[-1]} {t}"
        elif merged and len(t) < MIN_BLOCK_CHARS:
            merged[-1] = f"{merged[-1]} {t}"
        else:
            merged.append(t)
    return [Block(index=i + 1, text=t, words=len(t.split()), est_seconds=estimate_seconds(t))
            for i, t in enumerate(merged)]


def prepare(script: str, lexicon: dict[str, str] | None = None,
            max_seconds: float = MAX_BLOCK_SECONDS) -> list[Block]:
    return split_blocks(normalize(script, lexicon), max_seconds)
