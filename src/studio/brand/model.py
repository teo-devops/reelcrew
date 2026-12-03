"""Modelo de un brand kit. Fuente única de colores, tipografías, logos, movimiento y zonas del overlay.

Los 8 roles de color y las 4 tipografías de `REQUIRED_*` son los que usa el grafismo (gfx/scene.apply_brand);
un kit puede añadir más roles. Además del lado visual, un kit lleva cómo suena (`audio`), cómo se generan
imágenes y vídeos de la marca (`generation`) y anclas de consistencia: la marca no es solo una paleta.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

KIT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
REQUIRED_COLORS = ("accent_tech", "accent_local", "text", "muted", "ink", "card", "ok", "error")
REQUIRED_FONTS = ("display", "heading", "body", "mono")
COLOR_ROLE_HELP = {
    "accent_tech": "acento principal (conceptos, bordes activos)",
    "accent_local": "acento secundario (expresiones, CTA, avisos)",
    "text": "texto sobre fondo oscuro",
    "muted": "texto secundario",
    "ink": "fondo de tarjetas",
    "card": "superficie de tarjetas",
    "ok": "solo estados correctos",
    "error": "solo errores o bloqueos",
}


def normalize_hex(value: str) -> str:
    v = value.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", v):
        v = "#" + "".join(c * 2 for c in v[1:])
    if re.fullmatch(r"#[0-9a-fA-F]{8}", v):   # #RRGGBBAA: el alfa no es parte de la identidad del color
        v = v[:7]
    if not HEX.match(v):
        raise ValueError(f"Color '{value}' no es hexadecimal #RRGGBB")
    return v.upper()


class FontFile(BaseModel):
    family: str
    weight: int = 400
    style: str = "normal"
    file: str = ""                 # nombre dentro de fonts/ de la versión (vacío = falta descargarla)
    license: str = ""              # OFL-1.1, Apache-2.0...
    source: str = ""               # google | upload | url


class Logo(BaseModel):
    variant: str                   # primary, mono, icon, on-dark...
    file: str                      # nombre dentro de logos/ de la versión


class Source(BaseModel):
    type: str = "manual"           # manual | seed | dtcg | url | figma
    url: str = ""
    license: str = ""
    imported_at: str = ""
    by: str = ""


class BrandKit(BaseModel):
    id: str
    name: str
    version: int = 0               # 0 = semilla de config/brand (aún no publicada en el lago)
    description: str = ""
    colors: dict[str, str]
    fonts: dict[str, str]          # rol -> familia ("Inter Black")
    font_files: list[FontFile] = Field(default_factory=list)
    logos: list[Logo] = Field(default_factory=list)
    motion: dict[str, float] = Field(default_factory=dict)
    overlay: dict[str, Any] = Field(default_factory=dict)
    audio: dict[str, Any] = Field(default_factory=dict)          # voice_id, music_lufs, ducking_db, estilo
    generation: dict[str, str] = Field(default_factory=dict)     # prompt_prefix, negative_prompt
    consistency_anchors: list[str] = Field(default_factory=list)  # "el logo siempre arriba a la izquierda"...
    # Palabras que la marca dice y Whisper no conoce (nombres, productos, jerga): van a la transcripción como
    # pistas y su grafía es la canónica en subtítulos y rótulos (ADR-0011).
    vocabulary: list[str] = Field(default_factory=list)
    source: Source = Field(default_factory=Source)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not KIT_ID.match(v):
            raise ValueError("Id de kit inválido: minúsculas, números y guiones (2-48)")
        return v

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: dict[str, str]) -> dict[str, str]:
        out = {k: normalize_hex(c) for k, c in v.items()}
        missing = [r for r in REQUIRED_COLORS if r not in out]
        if missing:
            raise ValueError(f"Faltan roles de color: {', '.join(missing)}")
        return out

    @field_validator("fonts", mode="before")
    @classmethod
    def _fonts(cls, v: dict[str, Any]) -> dict[str, str]:
        # config/brand trae `files` (rutas locales de la semilla): no es una tipografía del kit
        out = {k: str(f).strip() for k, f in (v or {}).items() if k != "files" and isinstance(f, str)}
        missing = [r for r in REQUIRED_FONTS if not out.get(r)]
        if missing:
            raise ValueError(f"Faltan tipografías: {', '.join(missing)}")
        return out

    @model_validator(mode="after")
    def _overlay(self) -> BrandKit:
        for k in ("face_zone", "subtitle_band"):
            z = self.overlay.get(k)
            if z is not None and (len(z) != 2 or not 0 <= z[0] < z[1] <= 1920):
                raise ValueError(f"overlay.{k} debe ser [y0, y1] con 0 <= y0 < y1 <= 1920")
        return self

    def render_dict(self) -> dict[str, Any]:
        """Lo que espera el grafismo (gfx/render, gfx/scene): el formato histórico de config/brand."""
        return {"name": self.name, "colors": self.colors, "fonts": self.fonts, "motion": self.motion,
                "overlay": self.overlay, "version": self.version, "id": self.id}

    def storage_dict(self) -> dict[str, Any]:
        return self.model_dump(exclude={"id", "version"}, mode="json")
