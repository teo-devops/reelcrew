---
name: tool-comfyui
description: Detalles de ejecución en ComfyUI como proveedor de gen.image y gen.video - plantillas, parámetros, resoluciones y denoise. Úsala junto a genai-visual-direction cuando el proveedor sea ComfyUI.
---
# Proveedor: ComfyUI

No llamas a ComfyUI directamente: pides `capabilities.generate(...)` y un worker junto a la GPU
ejecuta el job. Tú no sabes (ni necesitas saber) si la GPU está en el cluster o en una máquina dedicada.

## Plantillas
- `capabilities.list_generation_templates()` → nombre, `family` (image|video) y parámetros.
- Solo puedes tocar los parámetros declarados en el `manifest.yaml` de cada plantilla.
- Imagen de entrada: pasa `input_asset_path` (ruta lakeFS de un frame); se mapea a `input_image`.

## Resoluciones de trabajo por aspecto (luego escalado)
9:16 → 768x1344 · 16:9 → 1344x768 · 1:1 → 1024x1024 · 4:5 → 896x1120

## Ajustes útiles
- img2img para coherencia con material real: denoise 0.35-0.6.
- Las plantillas de vídeo son caras: valida antes el encuadre con una imagen fija.
- Los jobs de vídeo pueden esperar en cola a que la GPU quede libre: es normal.

## Salidas
`silver/{project}/{asset_id}/genai/{job_id}/` con plantilla, parámetros y seed en metadatos.
