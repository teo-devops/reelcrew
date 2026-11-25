"""Preparación determinista del guion para síntesis (regla 3: medir y convertir con herramientas).

    normalize()     números, porcentajes, unidades y siglas -> palabras en el idioma de la voz (es / en);
                    léxico de la voz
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

# Tablas por idioma. Español: miles con punto y decimales con coma; inglés al revés.
UNITS: dict[str, dict[str, str]] = {
    "es": {"%": "por ciento", "€": "euros", "$": "dólares", "£": "libras", "GB": "gigas", "MB": "megas", "TB": "teras",
           "km": "kilómetros", "kg": "kilos"},
    "en": {"%": "percent", "€": "euros", "$": "dollars", "£": "pounds", "GB": "gigabytes", "MB": "megabytes",
           "TB": "terabytes", "km": "kilometers", "kg": "kilograms"},
}
SPELL: dict[str, dict[str, str]] = {
    "es": {
        "A": "a", "B": "be", "C": "ce", "D": "de", "E": "e", "F": "efe", "G": "ge", "H": "hache", "I": "i",
        "J": "jota", "K": "ka", "L": "ele", "M": "eme", "N": "ene", "Ñ": "eñe", "O": "o", "P": "pe", "Q": "cu",
        "R": "erre", "S": "ese", "T": "te", "U": "u", "V": "uve", "W": "uve doble", "X": "equis",
        "Y": "i griega", "Z": "zeta",
    },
    # En inglés las letras sueltas y separadas se leen bien tal cual ("G P U")
    "en": {},
}
POINT = {"es": "coma", "en": "point"}
LANGUAGES = tuple(UNITS)


def _num_re(language: str) -> re.Pattern[str]:
    units = "|".join(re.escape(u) for u in sorted(UNITS[language], key=len, reverse=True))
    thousands, decimal = (r"\.", ",") if language == "es" else (",", r"\.")
    number = rf"\d{{1,3}}(?:{thousands}\d{{3}})+(?:{decimal}\d+)?|\d+(?:{decimal}\d+)?"
    return re.compile(rf"(?<![\w.,])(?P<cur>[$€£])?(?P<num>{number})\s?(?P<unit>{units})?(?![\w])")


NUM_RE = {lang: _num_re(lang) for lang in LANGUAGES}
ACRONYM_RE = re.compile(r"\b[A-ZÑ]{2,5}\b")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _lang(language: str) -> str:
    lang = (language or "es").split("-")[0].lower()
    if lang not in LANGUAGES:
        raise ValueError(f"Idioma de guion no soportado '{language}': {list(LANGUAGES)}")
    return lang


class Block(BaseModel):
    index: int
    text: str
    words: int
    est_seconds: float


def _number(m: re.Match[str], lang: str) -> str:
    thousands, decimal = (".", ",") if lang == "es" else (",", ".")
    raw = m.group("num").replace(thousands, "")     # 1.200 (es) / 1,200 (en) -> 1200
    if decimal in raw:
        ent, dec = raw.split(decimal, 1)
        # decimales dígito a dígito en inglés ("three point five"), como número en español ("tres coma cinco")
        tail = " ".join(num2words(int(d), lang=lang) for d in dec) if lang == "en" else num2words(int(dec), lang=lang)
        words = f"{num2words(int(ent), lang=lang)} {POINT[lang]} {tail}"
    elif (lang == "en" and not m.group("unit") and not m.group("cur") and m.group("num") == raw
          and len(raw) == 4 and 1100 <= int(raw) <= 2099):
        words = num2words(int(raw), lang=lang, to="year")   # 2024 -> twenty twenty-four
    else:
        words = num2words(int(raw), lang=lang)
    if lang == "en":
        words = words.replace(",", "")    # "one thousand, two hundred": la coma metería una pausa
    unit = m.group("unit") or m.group("cur")   # "$5" se lee "five dollars", como "5 $"
    return f"{words} {UNITS[lang][unit]}" if unit else words


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    """Pronunciaciones de la voz. Va antes que las siglas: 'GPU' -> 'ge pe u' gana a la regla genérica."""
    for term in sorted(lexicon, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", lexicon[term], text)
    return text


def spell_acronyms(text: str, language: str = "es") -> str:
    letters = SPELL[_lang(language)]
    if not letters:     # inglés: letras separadas, el modelo las lee como siglas
        return ACRONYM_RE.sub(lambda m: " ".join(m.group(0)), text)
    return ACRONYM_RE.sub(lambda m: " ".join(letters.get(c, c.lower()) for c in m.group(0)), text)


def normalize(text: str, lexicon: dict[str, str] | None = None, language: str = "es") -> str:
    lang = _lang(language)
    text = apply_lexicon(text, lexicon or {})
    text = NUM_RE[lang].sub(lambda m: _number(m, lang), text)
    text = spell_acronyms(text, lang)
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
            max_seconds: float = MAX_BLOCK_SECONDS, language: str = "es") -> list[Block]:
    return split_blocks(normalize(script, lexicon, language), max_seconds)
