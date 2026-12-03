---
name: style-benchmark
description: Leer, aplicar y comparar el estilo de un vídeo de referencia (ritmo, subtítulos, rótulos, punch-ins, transiciones, color, línea gráfica). Úsala cuando un brief o un vídeo lleve `style_reference`, al leer la ficha de una referencia o al comparar varias.
---
# Benchmark de estilo

Una referencia es un vídeo cuyo estilo se quiere estudiar o replicar. Se analiza en dos capas (ADR-0012):

- **Medido** (`measured`): lo calcula el código sobre el vídeo y manda siempre. Plano medio (ASL) y cortes por
  minuto, cortes en los 3 primeros segundos, palabras por minuto, primera palabra, banda vertical y altura del
  subtítulo, palabras por golpe, mayúsculas, rótulos, punch-ins por minuto, reparto de transiciones, paleta,
  música bajo la voz.
- **Interpretado** (`interpreted`): la lectura de diseño sobre hojas de fotogramas. Tono, energía, elementos
  gráficos y dónde van, clase de fuente, animación y resaltado del subtítulo, patrón de hook, estructura, qué
  copiar y qué evitar. No lleva cifras: si una cifra hace falta, sale de `measured`.

## Leer una ficha
1. `reference_style(ref_id)`: `STYLE.md` resume lo medido y lo interpretado.
2. Cita cifras de `measured` tal cual («plano medio 1,5 s»), nunca estimaciones propias.
3. Lo que no aparece medido (por ejemplo, la animación de un rótulo) es interpretación: dilo así.

## Aplicar un estilo
- Copia la **estructura**, no el contenido: ritmo, densidad y posición del texto, tipo de elementos, hook.
- Las safe zones de **nuestra** red mandan: si el subtítulo de la referencia cae donde la interfaz lo tapa,
  se sube (`plan_overlay(style_reference=…)` ya lo ajusta y lo dice en `adjusted`).
- La marca manda en color y tipografía; de la referencia se toma solo cómo se usan (roles, contraste, cuánto).
- Ritmo: el plano medio objetivo admite ±25 %; un material con planos largos no se trocea artificialmente,
  se compensa con punch-ins en las palabras de énfasis.
- Criterios de aceptación: los del productor (ritmo, golpes de subtítulo, hook) son los que mide QA.

## Conformidad (QA)
`style_match` mide el master con la misma función que la referencia y lista los desvíos (plano medio,
banda y golpes del subtítulo, palabras por minuto, punch-ins). Avisa, no bloquea: un desvío justificado
(safe zone, material disponible, petición del brief) se explica en la entrega.

## Comparar varias
`compare_references(ref_ids, title)`: por medida, media, rango y dispersión. Dispersión ≤ 20 % = lo comparten
(es la convención del grupo); > 20 % = lo que distingue a cada uno. Usa lo compartido como punto de partida y
lo distintivo como decisión creativa explícita.
