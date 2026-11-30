---
name: captions-and-safe-zones
description: Subtítulos (quemados y SRT/VTT) y grafismo respetando las safe zones de cada plataforma. Úsala para subtítulos, títulos y lower thirds.
---
# Subtítulos y safe zones

Los subtítulos van en el idioma del vídeo (`video.language`), el mismo de su locución.

## Safe zones
Lee `platform_spec.safe_zone` (px desde el borde en la **referencia 1080x1920**): `top_px`, `bottom_px`,
`right_px`. En una entrega a otra resolución (Instagram 1440x2560) se escalan en proporción (×1,333); el
grafismo se diseña siempre en la referencia 1080 y se dibuja a la resolución de entrega.
Ningún texto ni elemento crítico dentro de esas franjas (UI de la app: botones, descripción, avatar).

## Subtítulos quemados
- Fuente de marca, 60-80 px en 1080x1920, contorno o caja para contraste.
- ≤ 2 líneas, ≤ 32 caracteres/línea, 1-3 palabras resaltadas por frase (color de acento).
- Sincronía con palabras de `transcript.json` (word timestamps). Sin errores ortográficos.

## SRT/VTT
Genera también `captions.srt` desde la transcripción corregida para subirlo como subtítulo nativo.

## Verificación
Exporta un frame por cada bloque de subtítulo y comprueba visualmente que no invade la safe zone.

## Base con subtítulos quemados
Si el material ya llega montado con subtítulos quemados (p. ej. una base editada por el talento):
- Se respetan: no se generan otros quemados ni se borran, recortan o desplazan los existentes.
- Los subtítulos son un **overlay encima del film**, nunca una franja reservada a la que se aparta el
  contenido: el grafismo nuevo se coloca fuera de su franja (≈ y 1380-1560 en 1080×1920).
- El SRT/VTT nativo sigue siendo recomendable: genéralo desde la transcripción corregida.
