---
name: tool-chatterbox
description: Detalles de ejecución de gen.voice con Chatterbox (Resemble AI, MIT) sobre ComfyUI en la GPU propia o RunPod - modelos por acento, parámetros, límites conocidos y fallos típicos. Úsala junto a voiceover-direction.
---
# Proveedor de voz: Chatterbox en ComfyUI

No llamas a ComfyUI: pides `capabilities.voiceover(...)` y el job va a la cola `comfy-voice`
(GPU propia; desborde a RunPod si está configurado). Plantillas: `voice_tts` (texto) y `voice_convert`
(guía grabada → timbre de la voz).

## Modelos (los elige la capacidad según el `accent` de la voz)
| Acento | Modelo |
|---|---|
| es-ES | `chatterbox-multilingual-es-es` (finetune de castellano peninsular) |
| es-LATAM / es-MX | `chatterbox-multilingual-es-mx-latam` |
| otros | `chatterbox` multilingüe general v3 (23 idiomas) |
Turbo es solo inglés: no se usa para español. Los finetunes de un idioma necesitan siempre referencia.

## Parámetros (presets por función; se afinan por voz en `voice.yaml`)
| | exaggeration | cfg_weight | temperature |
|---|---|---|---|
| hook | 0.7 | 0.4 | 0.85 |
| desarrollo | 0.5 | 0.5 | 0.75 |
| cierre | 0.6 | 0.45 | 0.8 |
- **Ojo:** con los pesos v3 `exaggeration` apenas cambia el resultado. La expresividad real sale de
  `temperature` y de un `cfg_weight` más bajo (más pausado). Si un hook necesita intención de verdad, usa
  guía grabada (`source_audio_path`).
- Referencia en otro idioma que el texto: baja `cfg_weight` hacia 0 para no arrastrar el acento.

## Salida
FLAC 24 kHz mono en `silver/{project}/{asset_id}/genai/{job_id}/<video_id>_clip_<NN>_<función>_*.flac`,
con plantilla, parámetros, semilla y voz (id + versión) en metadatos. Lleva marca de agua PerTh inaudible.

## Fallos típicos
- Repite o inventa palabras al final de un bloque largo → divide el bloque o regenera con otra semilla.
- Falla con frases muy cortas → `prepare_voiceover` ya une bloques de menos de 21 caracteres.
- Primer job lento: descarga de pesos (~2,6 GB por modelo) si no están precargados en la imagen.
