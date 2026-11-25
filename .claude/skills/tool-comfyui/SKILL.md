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

## Vídeo: `ltx_i2v` (imagen → vídeo) y `ltx_t2v` (texto → vídeo)
- Rehacer o animar un plano del material: `capabilities.extract_frame(asset_path, times_s, out_dir)` y el
  PNG como `input_image` de `ltx_i2v`; la indicación describe el MOVIMIENTO (cámara y sujeto), no la imagen.
- Por defecto 512x768 (9:16), 97 fotogramas a 24 fps (~4 s): cabe en una GPU de 8 GB. 16:9 → 768x512.
  `length` = 8·k + 1 (25, 49, 73, 97, 121); ancho y alto múltiplos de 32. El master escala al lienzo.
- `strength` < 1 deja más libertad respecto a la imagen (0.7-0.9 para variar el plano).
- Clips cortos: para un plano largo, encadena varios con el último fotograma del anterior como entrada.

## Salidas
`silver/{project}/{asset_id}/genai/{job_id}/` con plantilla, parámetros y seed en metadatos.
