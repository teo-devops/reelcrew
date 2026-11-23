---
name: production-task-decomposition
description: Descompone un CreativePlan en TaskGraphs (DAG) independientes por entregable, con roles, dependencias, criterios de aceptación y gates humanos. Úsala siempre que haya que planificar producción.
---
# Descomposición de producción en grafos

## Plantilla base de un entregable de vídeo social
```
genai-broll (genai-artist)          ← solo si needs_genai; ANTES del montaje si aporta planos
voiceover (voice-artist)            ← solo si needs_voiceover; ANTES del montaje: marca el ritmo del corte
edit-otio (story-editor)            [gate: picture lock]   → timeline.otio + preview mp4 (sin NLE)
 ├─ conform (finishing-editor)      → timeline en la NLE de acabado (capacidad timeline.conform)
 │   ├─ color-look (colorist)       [gate: look]   ┐
 │   ├─ audio-mix (sound-designer)                 ├─ paralelas sobre la timeline conformada
 │   └─ gfx-captions (motion-designer)             ┘
 └─ copy-meta (social-strategist)   ← puede ir en paralelo desde el inicio (solo depende del plan)
render-master (finishing-editor)    ← depende de color, audio, gfx      [gate: versión final]
thumbnail (genai-artist | motion-designer) ← depende de color-look
```

## Reglas
- Una tarea = un rol + un objetivo verificable. Ids en kebab-case y únicos por grafo.
- `depends_on` mínimo imprescindible: cada dependencia innecesaria es paralelismo perdido.
- El montaje de decisiones (`edit-otio`) NO necesita la NLE: itera rápido en el cluster con previews.
  La NLE (recurso escaso: workstations) entra solo desde `conform`.
- Pide CAPACIDADES, no herramientas: en los objetivos escribe "conformar el timeline", "renderizar el
  master con preset tiktok", "generar 3 variantes de b-roll", nunca el nombre de una aplicación.
- Criterios de aceptación medibles. Ejemplos:
  - "timeline.otio válido; duración 30 s ± 0.5 s; hook marcado en el primer clip"
  - "Loudness integrado -14 LUFS ± 1; true peak ≤ -1 dBTP"
  - "Subtítulos dentro de safe zone de tiktok; ≤ 2 líneas"
  - "Master 1080x1920 en silver/{campaign}/{deliverable}/master_v1.mp4"
  - "Voz en off en bloques ≤ 30 s; error de palabras ≤ 5 % por bloque; duración total 30 s ± 2 s"
- `human_gate` en: picture lock, look de color (solo el primero si comparten look) y render final.
  Con voz en off generada, añade gate en `voiceover` del primer entregable (aprueba voz y tono una vez).
- Si dos entregables comparten montaje base (p.ej. Reels y Shorts), duplica la tarea con la variante;
  los grafos deben seguir siendo independientes para ejecutarse en paralelo.
- Devuelve exactamente un TaskGraph por deliverable_id del plan.
