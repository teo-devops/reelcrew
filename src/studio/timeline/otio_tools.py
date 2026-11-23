"""OpenTimelineIO como CONTRATO del montaje.

El montador (humano o agente) no entrega "una timeline dentro de una NLE": entrega un `.otio`
en silver con sus decisiones. Los adaptadores lo materializan donde haga falta:
  - ffmpeg  -> borrador mp4 para revisar sin encender ninguna workstation (timeline.preview)
  - Resolve -> timeline real para acabado (timeline.conform)
  - (mañana) otra NLE: solo un adaptador nuevo.

Convención de referencias en el OTIO:
  clip.media_reference.target_url = ruta lakeFS del PROXY (silver/...)
  clip.metadata["studio"]["source"] = ruta lakeFS del ORIGINAL (bronze/...)  (para acabado)
Los proxies conservan la temporización del original, así que los source_range valen para ambos.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import opentimelineio as otio


def loads(text: str) -> otio.schema.Timeline:
    tl = otio.adapters.read_from_string(text, "otio_json")
    if not isinstance(tl, otio.schema.Timeline):
        raise ValueError("El fichero OTIO no contiene un Timeline")
    return tl


def dumps(tl: otio.schema.Timeline) -> str:
    return otio.adapters.write_to_string(tl, "otio_json")


def media_paths(tl: otio.schema.Timeline, prefer_source: bool = False) -> list[str]:
    """Rutas lakeFS referenciadas (proxy por defecto; original si prefer_source)."""
    out: list[str] = []
    for clip in tl.find_clips():
        p = clip_path(clip, prefer_source)
        if p and p not in out:
            out.append(p)
    return out


def clip_path(clip: otio.schema.Clip, prefer_source: bool = False) -> str | None:
    if prefer_source:
        src = (clip.metadata.get("studio") or {}).get("source")
        if src:
            return str(src)
    ref = clip.media_reference
    return getattr(ref, "target_url", None)


def relink(tl: otio.schema.Timeline, resolver: Callable[[str], Path], prefer_source: bool = False,
           ) -> otio.schema.Timeline:
    """Copia del timeline con target_url apuntando a ficheros locales (para importar en una NLE)."""
    local = tl.deepcopy()
    for clip in local.find_clips():
        p = clip_path(clip, prefer_source)
        if p:
            clip.media_reference = otio.schema.ExternalReference(
                target_url=resolver(p).resolve().as_uri(),
                available_range=clip.media_reference.available_range)
    return local


def summarize(tl: otio.schema.Timeline) -> dict[str, Any]:
    v = tl.video_tracks()
    return {
        "name": tl.name,
        "duration_s": round(tl.duration().to_seconds(), 3),
        "video_tracks": len(v),
        "audio_tracks": len(tl.audio_tracks()),
        "clips": [{"name": c.name, "path": clip_path(c),
                   "in_s": round(c.source_range.start_time.to_seconds(), 3),
                   "dur_s": round(c.source_range.duration.to_seconds(), 3),
                   "markers": [m.name for m in c.markers]}
                  for c in (v[0].find_clips() if v else [])],
    }


def build(name: str, fps: float, cuts: list[dict[str, Any]]) -> otio.schema.Timeline:
    """Atajo para agentes/tests: cuts = [{path, in_s, dur_s, name?, source?, marker?}, {gap_s}]"""
    tl = otio.schema.Timeline(name=name)
    track = otio.schema.Track(name="V1", kind=otio.schema.TrackKind.Video)
    tl.tracks.append(track)
    for c in cuts:
        if "gap_s" in c:
            track.append(otio.schema.Gap(source_range=otio.opentime.TimeRange(
                duration=otio.opentime.from_seconds(c["gap_s"], fps))))
            continue
        clip = otio.schema.Clip(
            name=c.get("name", Path(c["path"]).stem),
            media_reference=otio.schema.ExternalReference(target_url=c["path"]),
            source_range=otio.opentime.TimeRange(otio.opentime.from_seconds(c["in_s"], fps),
                                                 otio.opentime.from_seconds(c["dur_s"], fps)),
            metadata={"studio": {"source": c.get("source")}},
        )
        if c.get("marker"):
            clip.markers.append(otio.schema.Marker(name=c["marker"], marked_range=otio.opentime.TimeRange(
                otio.opentime.from_seconds(c["in_s"], fps), otio.opentime.from_seconds(0, fps))))
        track.append(clip)
    return tl
