---
name: social-copy-and-metadata
description: Copy y metadatos de publicación por plataforma - títulos, captions, hashtags, CTA, alt text y franja horaria, en copy.json. Úsala para empaquetar la publicación.
---
# Copy y metadatos

## Salida: `silver/{campaign}/{video_id}/{deliverable}/copy.json`
```json
{"platform": "tiktok", "title": "", "caption": "", "hashtags": [], "cta": "", "spoken_cta": "", "cta_note": "",
 "alt_text": "", "first_comment": "", "best_slot_local": "", "language": "es-ES"}
```
El copy va en el idioma del vídeo (`video.language`: es o en; `language` del JSON = es-ES / en-US / en-GB
según el acento de su voz). Un vídeo en inglés lleva copy, hashtags y CTA en inglés, no traducidos palabra a
palabra del español.

## Partes de lo que dice el vídeo
`semantics.json` junto a la transcripción del vídeo (o del conform) trae `summary`, `chapters`, `terms`,
`entities` (grafía canónica de nombres) y `cta` (el CTA **hablado**). Copia `cta.text` en `spoken_cta`: tu `cta`
escrito dice lo mismo con las palabras de la red; si difiere a propósito, explica por qué en `cta_note`. La
plataforma lo comprueba al entregar. Escribe los nombres como en `entities.canonical`. YouTube: los capítulos
de la descripción salen de `chapters` (en tiempos del montaje).

## Por plataforma
- **TikTok**: caption corto, conversacional, 3-5 hashtags específicos.
- **Reels**: primera línea = hook; saltos de línea; 3-8 hashtags; alt text descriptivo.
- **Shorts**: título < 60 caracteres con la palabra clave al inicio.
- **YouTube**: título + descripción con capítulos (timecodes del montaje) + 3 tags principales.
- **LinkedIn**: 1ª línea con dato o tesis; párrafos cortos; sin abuso de emojis; 3 hashtags.

## Reglas
- Voz de marca del brief. Claims solo si están en el brief.
- No repitas literalmente el texto del vídeo; compleméntalo.
