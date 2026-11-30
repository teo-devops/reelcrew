"""Subidas desde la web: tamaño acotado, tipo por contenido (magic bytes, no extensión) y nombre saneado.

Todo lo subido acaba en el lago por las librerías (voz, marca, playground); aquí solo se recibe a un
fichero temporal que el llamador borra (`with received(...)`).
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile

MB = 1024 * 1024


@dataclass(frozen=True)
class Rule:
    max_bytes: int
    types: tuple[str, ...]


RULES: dict[str, Rule] = {
    "audio":   Rule(50 * MB, ("wav", "flac", "mp3", "m4a", "ogg")),
    "consent": Rule(10 * MB, ("pdf", "png", "jpg")),
    "image":   Rule(15 * MB, ("png", "jpg", "webp", "svg")),
    "font":    Rule(5 * MB, ("ttf", "otf", "woff2", "woff")),
    "json":    Rule(2 * MB, ("json",)),
    "zip":     Rule(50 * MB, ("zip",)),
    "video":   Rule(500 * MB, ("mp4", "mov", "webm")),
}


def media_rule() -> Rule:
    """Material para bronze (vídeo, foto, audio). El tope global es el del vídeo; luego, el de su tipo."""
    from studio.config import get_settings

    return Rule(get_settings().upload_max_mb * MB, MEDIA_VIDEO + MEDIA_IMAGE + MEDIA_AUDIO + MEDIA_OVERLAY)


MEDIA_VIDEO = ("mp4", "mov", "webm")
MEDIA_IMAGE = ("jpg", "png", "webp", "heic")
MEDIA_AUDIO = ("wav", "mp3", "m4a", "flac", "ogg")
MEDIA_OVERLAY = ("ass", "srt")                      # grafismo o subtítulos hechos fuera, como capa (ADR-0011)
MEDIA_LIMIT_MB = {"image": 50, "audio": 500, "overlay": 20}   # el vídeo usa settings.upload_max_mb
_SRT_START = re.compile(rb"^\d+\r?\n\d{2}:\d{2}:\d{2}[,.]\d{3} --> ")
ZIP_MAX_ENTRIES = 200
_SVG_FORBIDDEN = re.compile(rb"<script|<foreignObject|\son[a-z]+\s*=|javascript:"
                            rb"|(?:href|src)\s*=\s*[\"']\s*(?:https?:|//|data:text)",
                            re.IGNORECASE)


def sniff(head: bytes) -> str:
    """Tipo real del fichero por sus primeros bytes ('' si no se reconoce)."""
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis"):
            return "heic"
        if brand in (b"M4A ", b"M4B "):
            return "m4a"
        return "mov" if brand == b"qt  " else "mp4"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    if head[:4] == b"%PDF":
        return "pdf"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpg"
    if head[:4] in (b"\x00\x01\x00\x00", b"true"):
        return "ttf"
    if head[:4] == b"OTTO":
        return "otf"
    if head[:4] == b"wOF2":
        return "woff2"
    if head[:4] == b"wOFF":
        return "woff"
    if head[:4] == b"PK\x03\x04":
        return "zip"
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if text[:13] == b"[Script Info]":
        return "ass"
    if _SRT_START.match(text):
        return "srt"
    if text[:1] in (b"{", b"["):
        return "json"
    if text[:5] == b"<?xml" or text[:4].lower() == b"<svg":
        return "svg"
    return ""


def safe_name(name: str, fallback: str = "fichero") -> str:
    stem = Path(name or "").name
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip(".-")[:80]
    return clean or fallback


def _check_content(path: Path, typ: str) -> None:
    if typ == "svg":
        data = path.read_bytes()
        if b"<svg" not in data.lower() or _SVG_FORBIDDEN.search(data):
            raise HTTPException(422, "SVG no admitido: lleva scripts, eventos o referencias externas")
    elif typ == "json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise HTTPException(422, f"JSON inválido: {e}") from e
    elif typ in ("ass", "srt"):
        try:
            data = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as e:
            raise HTTPException(422, "Subtítulos/grafismo: el fichero no está en UTF-8") from e
        if typ == "ass" and ("[Events]" not in data or "Dialogue:" not in data):
            raise HTTPException(422, "ASS sin sección [Events] o sin ningún Dialogue")
        if typ == "srt" and "-->" not in data:
            raise HTTPException(422, "SRT sin ningún tiempo «-->»")
    elif typ == "zip":
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except zipfile.BadZipFile as e:
            raise HTTPException(422, "ZIP dañado") from e
        if len(names) > ZIP_MAX_ENTRIES:
            raise HTTPException(422, f"El ZIP tiene {len(names)} ficheros (máximo {ZIP_MAX_ENTRIES})")
        if any(n.startswith(("/", "\\")) or ".." in Path(n).parts for n in names):
            raise HTTPException(422, "El ZIP tiene rutas fuera de su carpeta")


@dataclass(frozen=True)
class Received:
    path: Path        # fichero temporal, con la extensión de su tipo real
    name: str         # nombre original saneado
    type: str         # wav, png, ttf...
    size: int


@contextmanager
def received(file: UploadFile, kind: str) -> Iterator[Received]:
    """Guarda la subida en un temporal validado; lo borra al salir del bloque."""
    rule = media_rule() if kind == "media" else RULES[kind]
    tmp = Path(tempfile.mkdtemp(prefix="studio-up-"))
    try:
        raw = tmp / "upload"
        size = 0
        with raw.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > rule.max_bytes:
                    raise HTTPException(413, f"'{safe_name(file.filename or '')}' supera {rule.max_bytes // MB} MB")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, f"'{safe_name(file.filename or '')}' está vacío")
        with raw.open("rb") as f:
            typ = sniff(f.read(64))
        if typ not in rule.types:
            raise HTTPException(415, f"'{safe_name(file.filename or '')}' no es {kind} admitido "
                                     f"({', '.join(rule.types)}); su contenido parece '{typ or 'desconocido'}'")
        if kind == "media":
            family = ("image" if typ in MEDIA_IMAGE else "audio" if typ in MEDIA_AUDIO
                      else "overlay" if typ in MEDIA_OVERLAY else "video")
            limit = MEDIA_LIMIT_MB.get(family)
            if limit and size > limit * MB:
                raise HTTPException(413, f"'{safe_name(file.filename or '')}' supera {limit} MB ({family})")
        final = raw.rename(tmp / f"upload.{typ}")
        _check_content(final, typ)
        yield Received(path=final, name=safe_name(file.filename or "", f"fichero.{typ}"), type=typ, size=size)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
