# ADR-0005 · Voz en off con voz clonada (`gen.voice`)

Fecha: 2026-11-21 · Estado: aceptado

## Contexto
El estudio quiere generar voz en off sin límite para sus vídeos con su propia voz clonada, en castellano,
sin coste por uso y dentro de la misma plataforma que ya genera imagen y vídeo.

## Decisión
1. **Capacidad nueva `gen.voice`**, igual que `gen.image`/`gen.video`: GPU propia por defecto (cola
   `comfy-voice`), `comfy-remote` y desborde a `runpod-serverless` si está configurado. La familia de
   plantilla `voice` decide la capacidad.
2. **Modelo: Chatterbox Multilingual (Resemble AI, licencia MIT)** vía nodos de ComfyUI.
   - Castellano con el finetune `es-es` del Single Language Pack; Latinoamérica con `es-mx-latam`.
   - Dos plantillas: `voice_tts` (texto → voz) y `voice_convert` (guía grabada → timbre de la voz, para
     hooks donde la interpretación importa).
   - Cabe en ~8 GB de VRAM: un segundo worker comparte el ComfyUI de imagen; no hace falta otra GPU.
   - Se descartan: Turbo (solo inglés); proveedores de pago como defecto (regla 9); un servidor MCP
     propio para la voz (los agentes autónomos piden capacidades a la cola, no herramientas en directo).
3. **Biblioteca de voces en bronze** (`bronze/_voices/<voice_id>/v<n>/`): referencia, consentimiento
   firmado y `voice.yaml` (acento, léxico de pronunciación, presets). Inmutable y versionada; sin
   consentimiento no se genera. Se registra con `studio-voice register`.
   *Modificado por ADR-0008: el documento de consentimiento pasa a ser opcional.*
4. **Lo mecánico, con código** (`studio.voice.script`): números/siglas a palabras, léxico y bloques de
   ≤ 30 s cortados en final de frase. El agente solo decide lo que exige criterio.
5. **Rol `voice-artist`** con skills `voiceover-direction` (oficio, neutral) y `tool-chatterbox`.
   Va antes del montaje (`needs_voiceover` en el entregable; `voice_id` en el brief).
6. **QA medido** por bloque: transcripción vs. texto (error ≤ 5 %), duración y silencios largos.

## Consecuencias
- Toda salida lleva marca de agua PerTh (inaudible): trazabilidad de audio sintético.
- Resemble ya no vende Chatterbox como producto: los modelos siguen abiertos pero sin soporte comercial.
  Se fija la versión del paquete de nodos y de los pesos en la imagen de ComfyUI.
- Con los pesos v3, `exaggeration` apenas cambia el resultado: la expresividad se ajusta con
  `temperature`/`cfg_weight` o con guía grabada.
- Las plantillas de voz reciben audio como entrada: los workers aceptan `input_assets` (varios
  ficheros de lakeFS por job) además de la imagen de entrada de siempre.
