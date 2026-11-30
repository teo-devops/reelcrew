---
name: editing-otio-decisions
description: Montaje como decisiones - selects por transcripción y escenas, estructura por beats y entrega de un timeline OpenTimelineIO (.otio) con preview. Úsala para cualquier tarea de montaje o recorte.
---
# Montaje como decisiones (OTIO)

Tu entregable NO es una timeline dentro de una aplicación: es un **`timeline.otio`** en silver con
tus decisiones de corte, más un **preview mp4** para revisión. El acabado lo hará otro rol en la NLE.

## Flujo
1. **Material**: lee `silver/{project}/{asset_id}/transcript.md`: una línea por frase con id, tiempos, plano,
   pausas, `{muletilla: …}`, `{repite: …}` y `palabra(?)` dudosa (no el JSON de palabras, que es para máquinas).
   Más `scenes.json` y `contact.jpg` para lo visual. Elige con datos, no a ciegas.
2. **Estructura**: monta por los beats del plan creativo: hook (0-3 s) → desarrollo → payoff → CTA.
3. **Monta por frases** (lo normal en un vídeo hablado): `capabilities.edit_from_sentences(picks, out_path,
   branch)` con `picks = [{"sentences": ".../sentences.json", "ids": ["s004", "s010-s013", "s002"]}]` en el
   orden del montaje. Quita sola muletillas, falsos arranques y pausas > 0.3 s, pone márgenes y apunta cada clip
   al proxy con su original: **no calcules timecodes a mano**. Revisa el resumen que devuelve (duración y clips).
4. **Cortes a mano solo para lo que no es habla** (planos de recurso, b-roll): in/out en segundos alineados a
   palabras o a cambios de escena, y escribe el OTIO (JSON `otio_json`) con `medallion.write_json` en
   `silver/{campaign}/{video_id}/{deliverable_id}/timeline_v{n}.otio`:
   - una pista de vídeo `V1`; cada clip con `media_reference.target_url` = ruta del **proxy** silver
   - `metadata.studio.source` = ruta del **original** bronze (el acabado la usará)
   - `source_range` en el frame rate de la plataforma; marcador con el nombre del beat en su clip
   - huecos intencionados como `Gap`
   - cada objeto lleva su tipo en la clave **`"OTIO_SCHEMA"`** (no `OTIO_SchemaVersion`). Esqueleto:
     `{"OTIO_SCHEMA": "Timeline.1", "name": "...", "tracks": {"OTIO_SCHEMA": "Stack.1", "children":
     [{"OTIO_SCHEMA": "Track.1", "name": "V1", "kind": "Video", "children": [{"OTIO_SCHEMA": "Clip.1",
     "name": "...", "source_range": {"OTIO_SCHEMA": "TimeRange.1", "start_time": {"OTIO_SCHEMA":
     "RationalTime.1", "rate": 24, "value": 34}, "duration": {...}}, "media_reference":
     {"OTIO_SCHEMA": "ExternalReference.1", "target_url": "silver/..."}}]}]}}`
   - comprueba con `medallion.validate_timeline(path, branch)`: devuelve `valid` y, si falla, `error`
5. **Previsualiza**: `capabilities.preview_timeline(otio_path, branch, platform,
   out_path=silver/{campaign}/{video_id}/{deliverable_id}/preview_v{n}.mp4)`. Revisa duración y ritmo.
6. **Itera** hasta cumplir los criterios. Cada versión es un fichero nuevo (`_v2`): nunca sobrescribas.
7. `summary`: duración real, beats con timecodes, assets usados, ruta del OTIO y del preview.

## Reencuadre para vertical desde 16:9
El preview rellena el encuadre centrado. Si el sujeto no está centrado, anótalo en el marcador del
clip (`reframe: left|right|follow`) para que el acabado lo resuelva con precisión.
