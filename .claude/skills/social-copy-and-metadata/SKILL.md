---
name: social-copy-and-metadata
description: Copy y metadatos de publicación por plataforma - títulos, captions, hashtags, CTA, alt text y franja horaria, en copy.json. Úsala para empaquetar la publicación.
---
# Copy y metadatos

## Salida: `silver/{campaign}/{video_id}/{deliverable}/copy.json`
```json
{"platform": "tiktok", "title": "", "caption": "", "hashtags": [], "cta": "",
 "alt_text": "", "first_comment": "", "best_slot_local": "", "language": "es-ES"}
```
El copy va en el idioma del vídeo (`video.language`: es o en; `language` del JSON = es-ES / en-US / en-GB
según el acento de su voz). Un vídeo en inglés lleva copy, hashtags y CTA en inglés, no traducidos palabra a
palabra del español.

## Por plataforma
- **TikTok**: caption corto, conversacional, 3-5 hashtags específicos.
- **Reels**: primera línea = hook; saltos de línea; 3-8 hashtags; alt text descriptivo.
- **Shorts**: título < 60 caracteres con la palabra clave al inicio.
- **YouTube**: título + descripción con capítulos (timecodes del montaje) + 3 tags principales.
- **LinkedIn**: 1ª línea con dato o tesis; párrafos cortos; sin abuso de emojis; 3 hashtags.

## Reglas
- Voz de marca del brief. Claims solo si están en el brief.
- No repitas literalmente el texto del vídeo; compleméntalo.
