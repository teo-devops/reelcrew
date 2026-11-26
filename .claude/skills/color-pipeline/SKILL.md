---
name: color-pipeline
description: Criterio de color independiente de la herramienta - gestión de color, corrección primaria, look creativo, consistencia entre planos y validación en pantallas móviles. Úsala para tareas de color.
---
# Pipeline de color (oficio)

## Gestión de color
- Trabaja en un espacio de escena amplio (wide gamut / log intermedio) y transforma la entrada de
  cada cámara según sus metadatos (`probe.json`: perfil log, gamut).
- Salida para redes: Rec.709 gamma 2.4, o sRGB/Rec.709-A si la revisión es en Mac/móvil. Documenta cuál.

## Orden de operaciones por plano
1. Exposición y balance  2. Contraste/curva  3. Saturación
4. Pieles (aislar solo si hace falta)  5. Ventanas/viñeta
El look creativo se aplica de forma COMPARTIDA (a nivel de timeline o grupo), no plano a plano.

## Proceso
1. Elige un plano héroe por escena, gradúalo y guarda una referencia (still).
2. Iguala el resto contra esa referencia.
3. Aplica el look global; revisa scopes: sin clipping en pieles ni altas de producto; negros no
   aplastados salvo intención.
4. Exporta stills de referencia a `silver/{campaign}/{video_id}/{deliverable}/color/*.png` para la aprobación.
5. `summary`: decisiones de look, LUTs usadas (con licencia), planos problemáticos.

## Pantallas móviles
Evita sombras muy densas (se pierden con brillo bajo). Revisa también en sRGB.

## Medir (capacidad `media.color`)
Los scopes se leen con datos, no a ojo: la capacidad `media.color` devuelve por plano luma (p0.5/p99.5),
% de altas quemadas y negros aplastados, saturación global y de la zona magenta, tono de piel en grados y,
entre planos consecutivos, ΔE (CIE76) y diferencia de exposición en stops, antes y después del look.
Referencias: piel estable si se desplaza ≤ 5°; continuidad ΔE ≤ 3 y ≤ 0.1 stop.

La ejecución concreta en la herramienta está en su skill `tool-*`.
