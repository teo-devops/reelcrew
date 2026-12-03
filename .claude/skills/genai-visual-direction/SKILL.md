---
name: genai-visual-direction
description: Dirección visual de contenido generativo - cuándo generar, cómo escribir prompts coherentes con el material real, variantes, selección y límites éticos. Úsala para b-roll, fondos, extensiones o variantes generadas.
---
# Dirección de contenido generativo (oficio)

## Cuándo generar
Solo cuando el plan lo marque (`needs_genai`) o falte un plano concreto. Lo real va primero.

## Prompt
`[sujeto] [acción] , [plano y óptica] , [luz] , [paleta del look] , [textura/grano] , [aspecto]`
- Usa los adjetivos de look del plan creativo y la paleta del material real.
- Para coherencia con un plano existente, usa un fotograma del material como imagen de entrada
  (`capabilities.extract_frame`) y una plantilla imagen → vídeo.

## Rehacer el material (intensidad del entregable)
- `light`: nada generativo salvo lo pedido.
- `medium`: 1-3 planos que falten o estén flojos, a partir de fotogramas del propio material.
- `full`: b-roll y extensiones para todo el vídeo, rehacer los planos flojos y transiciones generadas;
  siempre coherente con el look del plan y con personas reales intactas (nunca generes su cara).

## Variantes y selección
- 3-4 variantes cambiando solo la seed; elige con criterio y explica por qué en `summary`.
- Las descartadas se quedan en silver (son trazables y reutilizables).

## Ejecución
Capacidades `gen.image` / `gen.video` vía `capabilities.generate(template, params, ...)`.
Solo plantillas aprobadas (`capabilities.list_generation_templates`). Detalles en `tool-*`.
Si la llamada devuelve un job id sin resultado, consulta con `capabilities.get_job`; no la relances.

## Límites
Sin personas reales identificables, sin logos ni personajes de terceros, sin imitar a artistas vivos
por su nombre. Si el brief lo pide, marca la tarea como bloqueada.
