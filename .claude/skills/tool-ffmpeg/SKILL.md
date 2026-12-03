---
name: tool-ffmpeg
description: Utilidades ffmpeg locales y deterministas (skill upstream ffmpeg-skill fijada en vendor/) - silencios, reencuadre, HDR a SDR, loudness, exports y verificación por plataforma. Úsala para preparar o comprobar media; no sustituye a las capacidades durables.
---
# ffmpeg-skill (utilidades locales)

La skill upstream está en `vendor/ffmpeg-skill/SKILL.md` (versión fijada en `vendor.lock.json`;
scripts en `vendor/ffmpeg-skill/scripts/`). Sin claves ni red: Python 3.10+ y FFmpeg 6.1+.

## Cuándo sí
- **Preparar** material antes de bronze/silver: base en HDR → SDR Rec.709, audio saturado, reencuadre.
- **Medir y verificar** (QA): loudness, true peak, negros, specs de plataforma — complementa
  `platform-specs-qa/scripts/check_master.py`.
- Personas en Claude Code que necesitan una operación puntual sobre un fichero local.

## Cuándo no
- Renders de entregables: van por capacidades (`render.master`, `timeline.preview`) para que queden en
  el medallón, con historial y reintentos. Un MP4 hecho a mano fuera del medallón no es un entregable.
- Montaje: el corte es un OTIO (`editing-otio-decisions`), no un MP4 editado directamente.

Reporta siempre el valor medido (no el objetivo) y la ruta lakeFS del fichero comprobado.

## ffmpeg 7.x en los pods (sintaxis que cambia)
- `amix=inputs=N` (no existe `n=`); `normalize=0` para que no baje el nivel de cada entrada.
- Grafo desde fichero: `-/filter_complex grafo.txt` (`-filter_complex_script` ya no existe).
- SFX con retardo: `adelay=1500:all=1` (ms, todas las pistas); `apad` + `atrim` para cuadrar duración.
- Medir: `-af ebur128=peak=true -f null -` (integrado `I:` y `Peak:` en el resumen final).
