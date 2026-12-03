---
name: thumbnail-cover-design
description: Diseño de miniaturas de YouTube y portadas de Reels/TikTok - composición, texto, contraste y recorte de grid. Úsala para cualquier imagen de portada.
---
# Miniaturas y portadas

## Principios
- Un foco visual (cara/producto) + máximo 3-4 palabras de texto.
- Contraste alto y legible a 120 px de ancho (prueba reduciendo la imagen).
- Coherente con el contenido: la miniatura promete lo que el vídeo cumple.
- Reels: diseña 9:16 pero con lo importante dentro del recorte 4:5 central (grid del perfil).

## Proceso
1. Extrae 5 frames candidatos del master (picos de emoción/acción) o genera un fondo con la capacidad `gen.image`.
2. Compón: sujeto en tercio, texto en el lado opuesto, color de marca como acento.
3. Exporta: YouTube 1280x720 < 2 MB · Reels/TikTok 1080x1920.
4. Sube a `silver/{campaign}/{video_id}/{deliverable}/thumb_v{n}.png`.
