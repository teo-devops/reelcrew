---
name: brief-to-creative-plan
description: Convierte un brief de marketing/creativo en un CreativePlan con concepto, mensaje, look, sonido y entregables por plataforma. Úsala al arrancar una campaña o al revisar un plan rechazado.
---
# Brief → Plan creativo

## Proceso
1. **Destila el objetivo**: ¿qué debe pensar/sentir/hacer la audiencia tras verlo? Una frase.
2. **Inventario de material**: revisa `silver/*/contact.jpg`, `transcript.json`, `scenes.json`.
   Anota los 5-10 momentos más fuertes con asset + timecode. El concepto se apoya en ellos.
2b. **Idioma por vídeo**: cada vídeo del brief tiene su `language` (es / en) y su `voice_id`. Piensa hook,
   mensaje y copy en ese idioma (no traduzcas el del otro vídeo palabra a palabra).
2c. **Qué pidió la persona** (`video.treatments`, ADR-0009). Lo marcado es **obligatorio** y el sistema lo
   impone después en código; lo no marcado lo decides tú:
   - `edit`: `new_edit` = montaje nuevo con cortes (`full_edit`) · `keep_edit` = se mantiene el vídeo subido y
     se trabaja encima (`overlay_on_base`, base = ese vídeo) · `auto` = decide tú.
   - `captions` → `needs_captions` · `motion` → `needs_motion` · `voiceover` → `needs_voiceover` ·
     `genai` → `needs_genai` · `images` → `needs_thumbnail` · `grade_mix` → `needs_grade_mix`.
   - `intensity` (cópiala al entregable) fija cuánto se transforma el material:
     - `light`: pulir lo que hay. Cortes de ritmo, subtítulos, poco grafismo, nada generativo salvo lo pedido.
     - `medium`: reestructurar por beats, grafismo en los momentos clave, 1-3 planos generados si faltan.
     - `full`: rehacer a fondo. Nuevo hook, grafismo y animación en todo el vídeo, planos generados (b-roll,
       extensiones, rehacer planos flojos a partir de sus fotogramas), voz si encaja.
   En el campo `notes` del entregable explica en una línea cómo aplicas la intensidad.
3. **Concepto**: una idea, no tres. Formato "X que Y" (p.ej. "El backstage que explica el producto").
4. **Por plataforma** (lee `config/platforms.yaml`):
   - TikTok: nativo, crudo, persona a cámara, tendencia sonora si encaja. 15-45 s.
   - Reels: más estético, loop limpio, portada 4:5 cuidada. 7-30 s.
   - Shorts: narrativa clara, payoff fuerte, 20-55 s.
   - YouTube 16:9: profundidad, capítulos, miniatura crítica.
   - LinkedIn: valor profesional, subtítulos obligatorios, sin audio-dependencia.
5. **Hook** por entregable: describe frame 1, primera frase/texto y el sonido de arranque.
6. **Beats**: 3-6 beats con duración aproximada que sume la duración objetivo.
7. **Look & sonido**: 3 adjetivos + referencias concretas (paleta, contraste, grano; ritmo musical, BPM).
7b. **Modo de edición** por entregable: `edit_mode: overlay_on_base` + `base_asset` cuando el material ya
   llega montado (solo grafismo como capa, la base no se toca); `full_edit` en el resto.
8. **Riesgos y plan B**: falta de planos, derechos, claims. Marca `needs_genai` si el plan B es generativo.
9. **Voz en off**: marca `needs_voiceover` si el entregable lleva locución generada. Solo con la voz del
   vídeo (`video.voice_id`), que debe estar en la biblioteca; si no hay voz, la locución es humana.

## Antipatrones
- Mismo vídeo recortado para todas las plataformas sin adaptar hook ni duración.
- Hooks que dependen de audio en LinkedIn o feeds silenciados.
- Conceptos que requieren material que no existe en silver.
