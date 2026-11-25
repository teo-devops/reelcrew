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
| en-US / en-GB | `chatterbox` multilingüe general v3 con `language=en` |
| otros | `chatterbox` multilingüe general v3 (23 idiomas) |
El acento (US/UK, peninsular/latino) lo pone la **grabación de referencia**, no el modelo: una voz en-GB es
una grabación con acento británico. Turbo es solo inglés y no está instalado en la GPU: sería una mejora para
voces en-US/en-GB (descargar el modelo en `infra/gpu-box` y comprobar que el nodo lo admite). Los finetunes
de un idioma necesitan siempre referencia.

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

## Estudio de voz (web → Voces) y laboratorio
- **Alta**: referencia y acento (+ documento de consentimiento opcional, ADR-0008) → v1 en
  `bronze/_voices/<id>/v1/`. Una voz revocada (`revoked.yaml`) deja de generar en todas sus versiones.
- **Optimizar referencia** (`voice.prepare`, ffmpeg en `studio-media`): mono 44.1 kHz, 10-30 s, silencios
  recortados, loudnorm −23 LUFS y `afftdn` opcional. Sale en silver del playground; publicarla = versión nueva.
- **Lote A/B** (`VoiceBatchWorkflow`): por take, `gen.voice` en la GPU y `qa.voice` medido. Rejilla de
  `exaggeration` 0-2, `cfg_weight` 0-1, `temperature` 0.05-2 × semillas, máx. 12 takes. Salidas en la rama
  `playground-<persona>`, en `silver/_voicelab/<voz>/<lote>/`.
- **Presets y léxico**: se editan como borrador y se publican como versión nueva (bronze inmutable).

## Salida
FLAC 24 kHz mono en `silver/{project}/{asset_id}/genai/{job_id}/<video_id>_clip_<NN>_<función>_*.flac`,
con plantilla, parámetros, semilla y voz (id + versión) en metadatos. Lleva marca de agua PerTh inaudible.

## Fallos típicos
- Repite o inventa palabras al final de un bloque largo → divide el bloque o regenera con otra semilla.
- Falla con frases muy cortas → `prepare_voiceover` ya une bloques de menos de 21 caracteres.
- Primer job lento: descarga de pesos (~2,6 GB por modelo) si no están precargados en la imagen.
