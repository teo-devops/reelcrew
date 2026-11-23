---
name: silver-enrichment
description: Genera la capa silver a partir de bronze - proxies, audio, transcripción con timecodes, detección de escenas, hojas de contacto y tags. Úsala para preparar material para que los agentes creativos trabajen.
---
# Enriquecimiento BRONZE → SILVER

Ruta: `silver/{project}/{asset_id}/` (asset_id = primeros 16 hex del sha256 del original)

| Artefacto        | Herramienta                          | Para qué                                |
|------------------|--------------------------------------|-----------------------------------------|
| proxy.mp4        | ffmpeg H.264 1080p CRF23 faststart   | revisión rápida y montaje offline       |
| audio.wav        | ffmpeg mono 16 kHz                   | transcripción                           |
| transcript.json  | faster-whisper (word timestamps)     | selects por contenido, subtítulos       |
| scenes.json      | PySceneDetect (ContentDetector)      | cortes naturales, selects visuales      |
| contact.jpg      | ffmpeg fps=1/2 tile 6x6              | que un agente "vea" el clip en 1 imagen |
| tags.json        | modelo visión (opcional)             | búsqueda: lugar, sujeto, plano, emoción |

## Comandos de referencia
```bash
scenedetect -i proxy.mp4 detect-content list-scenes -f scenes.csv
python -c "from faster_whisper import WhisperModel as W; ..."   # ver scripts/transcribe.py
```
Lo básico (probe, proxy, audio, contact) lo hace la activity `enrich_to_silver` automáticamente.
Transcripción y escenas se ejecutan en la cola `studio-media` (GPU recomendable para whisper).

## Calidad
- Todo artefacto silver lleva `meta.source` apuntando al bronze original.
- Timecodes siempre en segundos float + fps del original en el JSON.
