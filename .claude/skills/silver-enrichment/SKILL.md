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
| transcript.json  | faster-whisper (word timestamps)     | subtítulos y grafismo (máquinas)        |
| sentences.json   | studio.transcript.view               | montar por frases (edit_from_sentences) |
| transcript.md    | studio.transcript.view               | lo que lee un agente o una persona      |
| scenes.json      | PySceneDetect (ContentDetector)      | cortes naturales, selects visuales      |
| contact.jpg      | ffmpeg fps=1/2 tile 6x6              | que un agente "vea" el clip en 1 imagen |
| tags.json        | modelo visión (opcional)             | búsqueda: lugar, sujeto, plano, emoción |

## Transcripción y escenas: capacidad `media.transcribe`
`capabilities.transcribe(asset_path, out_dir=silver/{campaign}/{video_id}/{asset_id}, branch, language)`
deja `transcript.json` (palabras con tiempos) y `scenes.json` en silver, ejecutado en `studio-media`.
No instales faster-whisper ni opencv en tu entorno: usa la capacidad (un job por toma; tarda minutos,
consulta `get_job` si devuelve un id). Referencia del formato: `scripts/transcribe.py`.
**La plataforma ya lo hace sola al empezar la campaña**: `enrich_to_silver` (probe, proxy, audio y contact, varios
vídeos a la vez, y cada contenido una vez: los duplicados quedan en `silver/{campaña}/enrich.json`), y después
`transcript.json` + `scenes.json` de cada proxy, en el idioma de su vídeo. Lánzala a mano solo para material que
llegue más tarde, o para retranscribir con otro idioma o modelo.

## Calidad
- Todo artefacto silver lleva `meta.source` apuntando al bronze original.
- Timecodes siempre en segundos float + fps del original en el JSON.
