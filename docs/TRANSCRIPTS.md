# Transcripciones: de lo dicho al montaje y al grafismo

Cómo se crea, se ejecuta y se usa la transcripción de cada vídeo (ADR-0011).

## El flujo
```
bronze (vídeo) ─ enrich_to_silver ─ proxy.mp4 ─ media.transcribe ─┬─ transcript.json  (palabras con tiempo y confianza)
                                                                    ├─ scenes.json      (planos)
                                                                    ├─ sentences.json   (frases sNNN marcadas)
                                                                    └─ transcript.md    (vista para leer)
                                         text.semantics (LLM + validación) ─ semantics.json
```
- **Al empezar la campaña** se hace todo esto para cada vídeo del material, en paralelo y con el idioma y el
  vocabulario del brief y del kit.
- **Antes del grafismo**, el motion-designer transcribe el conform (los tiempos del montaje) y pide su
  semántica (`analyze_transcript`).

## Quién usa qué
| Pieza | La usa | Para |
|---|---|---|
| `transcript.md` | story-editor, creative-director, social-strategist | entender el vídeo sin leer JSON |
| `sentences.json` | `edit_from_sentences` | montar por ids de frase, sin timecodes a mano |
| `transcript.json` | plan de grafismo, subtítulos | tiempos de palabra exactos |
| `semantics.json` | plan de grafismo, motor `ass`, copy, guardrail | colores por término, grafía, pastillas, CTA |

## El caso del overlay externo (2026-11-30)
Un `.ass` de 1440×2560 generado por otra IA. El lint (`lint_overlay`) encontró en él:
- **10 subtítulos en la franja inferior** de Instagram (los últimos 600 px a 1440): ahí van la descripción, la
  música y el CTA de la app.
- **3 pastillas bajo la cabecera** de la app (los primeros 293 px) y **5 rótulos en la columna de botones**.
- **Montserrat ExtraBold/Black sin instalar**: libass las sustituye por otra (la imagen ya trae
  `fonts-montserrat`).
- **El CTA rotulado («SÍGUENOS PARA MÁS») distinto del hablado** («Sígueme para más actualizaciones»).
- **«HOMELAB» y «HOME LAB»** en el mismo vídeo.

El motor `ass` de la plataforma genera el mismo tipo de grafismo (palabra a palabra, color por clase de
término, pastilla por capítulo, CTA), con estas reglas cumplidas por construcción.
