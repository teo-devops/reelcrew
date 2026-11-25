---
name: voiceover-direction
description: Oficio de la voz en off con voces de la biblioteca - qué voz e idioma, guion para síntesis, bloques, expresividad por escena, guía grabada y QA medido. Úsala siempre que un entregable lleve locución generada.
---
# Voz en off con voz clonada (oficio)

## 0. Qué voz y en qué idioma (bloqueante)
- Solo se usan voces de la biblioteca (`capabilities.voice_library()`). Si el brief pide la voz de alguien
  que no está en la biblioteca, o imitar a una persona real, la tarea queda bloqueada: no se busca otra vía.
  El documento de consentimiento es opcional en la biblioteca (ADR-0008); una voz revocada no se usa nunca.
- Cada vídeo del brief tiene su `language` (es / en) y su `voice_id` (si no, los de la campaña). Locuta
  cada vídeo en su idioma con su voz. El acento (es-ES, en-US, en-GB…) viene de la voz, no del guion.

## 1. Elegir modo por bloque
- **Desde texto** (por defecto): variantes, A/B de hooks, producción en serie.
- **Desde guía grabada** (`source_audio_path`): una persona graba el bloque con su ritmo, pausas e
  intención y solo se cambia el timbre. Úsalo cuando la interpretación decide el resultado: hook clave,
  humor, ironía, cifras con énfasis. La guía se ingesta en bronze como cualquier otro material.

## 2. Guion para síntesis
1. Escribe para el oído: frases cortas, una idea por frase, sujeto al principio.
2. Coma = pausa breve; punto = pausa larga y cierre. Sin puntos suspensivos ni paréntesis.
3. Interrogaciones solo si la frase debe sonar a pregunta.
4. Pasa el guion por `capabilities.prepare_voiceover(script, voice_id)`: convierte números, siglas y
   símbolos a palabras en el idioma de la voz (es: «tres coma cinco gigas»; en: «three point five
   gigabytes», años como «twenty twenty-four»), aplica el léxico de la voz y corta en bloques. No lo hagas a mano.
5. Revisa los bloques: si un término extranjero suena mal en la prueba, propón su escritura fonética para el
   léxico de la voz (lo añade una persona registrando una versión nueva); no reescribas todo el guion.

## 2b. Muestra antes que serie (sample gate)
Antes de locutar el vídeo entero, prueba el bloque más difícil (cifras, nombres, el hook):
1. Lanza un lote A/B con `capabilities.voice_batch(voice_id, texto, función, seeds, grid)`: el mismo texto
   con varias combinaciones de expresividad, ritmo y variación, y varias semillas (máx. 12 takes).
2. Lee las medidas con `capabilities.voice_take(voice_id, batch_id)` y elige el take que pase el QA con la
   duración más cercana a la estimada.
3. Usa esa combinación y semilla en todos los bloques del vídeo. Si mejora el preset de la voz, propónlo a
   una persona: los presets y el léxico se publican como versión nueva en el estudio de voz (web → Voces).

## 3. Bloques
- ≤ 30 s cada uno (~75 palabras), cortados en final de frase. Más largo degrada ritmo y timbre.
- Un fichero por bloque: `<video_id>_clip_<NN>_<función>`. Se regenera solo el que falla.
- Función de cada bloque: `hook` (0-15 s), `desarrollo`, `cierre` (CTA). Decide el preset de expresividad.
- Misma semilla en todos los bloques del vídeo (la pone la capacidad). Para regenerar un bloque que falla,
  cambia la semilla solo en ese bloque y anótala en el resultado.

## 4. QA (antes de entregar al montaje)
Medido, nunca a oído del modelo: `capabilities.qa_voice(audio_path, texto, branch, voice_id)` (capacidad
`qa.voice`; queda registrado como job). Sin MCP, el mismo cálculo en local:
```bash
python .claude/skills/voiceover-direction/scripts/check_voiceover.py bloque.flac "texto del bloque"
```
- Palabras omitidas o inventadas: tasa de error ≤ 5 % frente al texto preparado.
- Duración real vs. estimada (±25 %, campo `duration_ratio`); sin silencios de más de 1,2 s.
- Reporta en `summary` la tabla: bloque, ruta lakeFS, duración medida, semilla, error de palabras.
El loudness final no se toca aquí: es de la mezcla.

## 5. Entrega
Los bloques quedan en silver de la rama de la campaña. Indica al montaje el orden y la duración medida
de cada uno para que monte la pista de voz en el timeline.
