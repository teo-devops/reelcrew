# Plantillas ComfyUI aprobadas

Cada carpeta = una plantilla:
```
<nombre>/workflow.json   # exportado con "Export (API)" desde ComfyUI
<nombre>/manifest.yaml   # family (image|video), descripción, parámetros expuestos -> nodo.input
```
`family` decide la capacidad (`gen.image` / `gen.video` / `gen.voice`) y por tanto la COLA y la máquina:
las plantillas de vídeo van a las GPUs con modelos de vídeo cargados (cola `comfy-video`), las de
imagen a `comfy-image`. Así cada instancia de ComfyUI mantiene sus modelos calientes en VRAM.

Para añadir una de vídeo (Wan / LTX / la que uséis): monta y prueba el grafo en ComfyUI, exporta
en formato API, crea la carpeta con `family: video` y declara solo los parámetros que el agente
puede tocar (prompt, seed, duración en frames, imagen de entrada como `input_image`).

## Voz (`family: voice` -> `gen.voice`, cola `comfy-voice`)
- `voice_tts`: texto -> voz clonada (nodo `ChatterboxMTLTTS`).
- `voice_convert`: locución guía grabada -> mismo ritmo con el timbre de la voz clonada (nodo `ChatterboxVC`).

Requiere en la imagen de ComfyUI el paquete de nodos `ComfyUI-Chatterbox` (wildminder) con versión fijada,
`resemble-perth` (marca de agua) y los pesos `chatterbox` y `chatterbox-multilingual-es-es` precargados en
`models/` (si no, se descargan en el primer job). Las entradas de tipo `input` las rellena el worker
con ficheros de lakeFS (`input_assets`); los agentes usan `capabilities.voiceover()`.
