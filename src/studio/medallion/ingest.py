"""Ingesta determinista a BRONZE (sin LLM). Uso:

    studio-ingest /media/tarjeta_A --project lanzamiento-x --device fx3-a --date 2026-11-19

- Calcula sha256 (deduplicación + integridad), guarda sidecar .probe.json, nunca sobrescribe.
- Hace commit en `main`: bronze es el 'registro de verdad' compartido por todas las campañas.
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
from pathlib import Path

from studio.medallion import bronze_path, media
from studio.medallion.store import MediaStore

MEDIA_EXT = {".mov", ".mp4", ".mxf", ".braw", ".r3d", ".wav", ".mp3", ".jpg", ".png", ".dng", ".tif"}


def ingest_folder(folder: Path, project: str, device: str, shoot_date: date, branch: str = "main") -> list[str]:
    store = MediaStore()
    written: list[str] = []
    for f in sorted(p for p in folder.rglob("*") if p.suffix.lower() in MEDIA_EXT):
        dst = bronze_path(project, shoot_date, device, f.name)
        if store.exists(dst, branch):
            print(f"skip (ya existe, bronze es inmutable): {dst}")
            continue
        checksum = media.sha256(f)
        kind = "audio" if f.suffix.lower() in {".wav", ".mp3"} else (
            "image" if f.suffix.lower() in {".jpg", ".png", ".dng", ".tif"} else "video")
        try:
            probe = media.probe(f)
        except Exception as e:  # noqa: BLE001 - formatos RAW pueden no ser legibles por ffprobe
            probe = {"error": str(e)}
        store.put_file(f, dst, branch, kind, {"sha256": checksum})
        store.put_json({"sha256": checksum, "probe": probe, "source_name": f.name}, f"{dst}.probe.json", branch)
        written.append(dst)
        print(f"ok  {dst}")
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
