"""Ingesta determinista a BRONZE (sin LLM). Uso:

    studio-ingest /media/tarjeta_A --project lanzamiento-x --device fx3-a --date 2026-11-19

- Calcula sha256 (deduplicación + integridad), guarda sidecar .probe.json, nunca sobrescribe.
- Hace commit en `main`: bronze es el 'registro de verdad' compartido por todas las campañas.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from studio.medallion import bronze_path, media
from studio.medallion.store import MediaStore

MEDIA_EXT = {".mov", ".mp4", ".mxf", ".braw", ".r3d", ".wav", ".mp3", ".jpg", ".png", ".dng", ".tif",
             ".webm", ".m4a", ".flac", ".webp", ".heic", ".jpeg"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".dng", ".tif", ".webp", ".heic"}
OVERLAY_EXT = {".ass", ".srt"}     # grafismo o subtítulos hechos fuera (ADR-0011): una capa sobre el vídeo


@dataclass(frozen=True)
class IngestResult:
    path: str
    kind: str
    skipped: bool           # ya existía: bronze es inmutable, no se reemplaza
    probe: dict[str, Any]


def kind_of_ext(suffix: str) -> str:
    s = suffix.lower()
    return ("audio" if s in AUDIO_EXT else "image" if s in IMAGE_EXT else "overlay" if s in OVERLAY_EXT
            else "video")


def ingest_file(store: Any, local: Path, project: str, device: str, shoot_date: date, *, branch: str = "main",
                name: str | None = None, by: str = "", commit: bool = True) -> IngestResult:
    """Un fichero a bronze: sha256, sidecar `.probe.json`, nunca sobrescribe. Lo usan la CLI y la web."""
    dst = bronze_path(project, shoot_date, device, name or local.name)
    kind = kind_of_ext(Path(dst).suffix)
    if store.exists(dst, branch):
        return IngestResult(path=dst, kind=kind, skipped=True, probe={})
    checksum = media.sha256(local)
    try:
        probe = {} if kind == "overlay" else media.probe(local)
    except Exception as e:  # noqa: BLE001 - formatos RAW pueden no ser legibles por ffprobe
        probe = {"error": str(e)}
    store.put_file(local, dst, branch, kind, {"sha256": checksum})
    store.put_json({"sha256": checksum, "probe": probe, "source_name": name or local.name,
                    **({"uploaded_by": by} if by else {})}, f"{dst}.probe.json", branch)
    if commit:
        who = f" por {by}" if by else ""
        store.commit(branch, f"bronze: ingest {dst}{who}",
                     {"project": project, "device": device, "date": shoot_date.isoformat(), "by": by or "cli"})
    return IngestResult(path=dst, kind=kind, skipped=False, probe=probe)


def ingest_folder(folder: Path, project: str, device: str, shoot_date: date, branch: str = "main") -> list[str]:
    store = MediaStore()
    written: list[str] = []
    for f in sorted(p for p in folder.rglob("*") if p.suffix.lower() in MEDIA_EXT):
        r = ingest_file(store, f, project, device, shoot_date, branch=branch, commit=False)
        if r.skipped:
            print(f"skip (ya existe, bronze es inmutable): {r.path}")
            continue
        written.append(r.path)
        print(f"ok  {r.path}")
    if written:
        store.commit(branch, f"bronze: ingest {len(written)} files {project}/{device}",
                     {"project": project, "device": device, "date": shoot_date.isoformat()})
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingesta a capa bronze")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--project", required=True)
    ap.add_argument("--device", required=True)
    ap.add_argument("--date", type=date.fromisoformat, default=None)
    a = ap.parse_args()
    ingest_folder(a.folder, a.project, a.device, a.date or datetime.now(UTC).date())


if __name__ == "__main__":
    main()
