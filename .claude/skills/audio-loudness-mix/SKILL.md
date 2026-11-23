---
name: audio-loudness-mix
description: Mezcla y normalización de loudness por plataforma con verificación ebur128. Úsala para limpieza de diálogo, música, SFX y masterizado de audio.
---
# Mezcla y loudness

## Buses
`DIA` (voz) · `MUS` (música) · `SFX` · `MASTER`

## Cadena de diálogo
Noise reduction suave → EQ (HPF 80 Hz, presencia 2-5 kHz) → de-esser → compresor 3:1 → limitador.

## Música
Ducking con sidechain desde `DIA` (-8 a -12 dB). En los 0-3 s, música con ataque para el hook.

## Objetivos (lee `platform_spec`)
- Integrado: `loudness_lufs` ± 1 LU (social típico: -14 LUFS; LinkedIn: -16).
- True peak ≤ `true_peak_dbtp` (−1 dBTP).

## Verificación obligatoria
```bash
ffmpeg -hide_banner -nostats -i master.mp4 -filter_complex ebur128=peak=true -f null - 2>&1 | tail -12
```
Reporta en `summary` el valor medido, no el objetivo.

## Derechos
Solo música/SFX de la librería con licencia o indicada en el brief. Anota pista y licencia en `summary`.
