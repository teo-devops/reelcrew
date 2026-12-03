---
name: production-task-decomposition
description: Descompone un CreativePlan en TaskGraphs (DAG) independientes por entregable, con roles, dependencias, criterios de aceptación y gates humanos. Úsala siempre que haya que planificar producción.
---
# Descomposición de producción en grafos

## Plantilla base de un entregable de vídeo social
```
genai-broll (genai-artist)          ← solo si needs_genai; ANTES del montaje si aporta planos (a partir de
                                      fotogramas del material con extract_frame + plantilla ltx_i2v)
voiceover (voice-artist)            ← solo si needs_voiceover; ANTES del montaje: marca el ritmo del corte
edit-otio (story-editor)            [gate: picture lock]   → timeline.otio + preview mp4 (sin NLE)
 ├─ conform (finishing-editor)      → timeline en la NLE de acabado (capacidad timeline.conform)
 │   ├─ color-look (colorist)       [gate: look]   ┐
 │   ├─ audio-mix (sound-designer)                 ├─ paralelas sobre la timeline conformada
 │   └─ gfx-captions (motion-designer)             ┘  ← capa con alfa (gfx.overlay) que el conform integra
 └─ copy-meta (social-strategist)   ← puede ir en paralelo desde el inicio (solo depende del plan)
render-master (finishing-editor)    ← depende de color, audio, gfx      [gate: versión final]
thumbnail (genai-artist | motion-designer) ← depende de color-look
```

### Acabado sin NLE (por defecto, cuando la NLE de acabado no está habilitada)
Mismo grafo con otro orden en el acabado (no hay timeline de NLE sobre la que trabajar en paralelo):
```
edit-otio ─┬─ color-look (colorist)      → look_v1.json         [gate: look]
           ├─ audio-mix (sound-designer)  → timeline_mix_v1.otio (voz, música, ganancias)
           └─ gfx-captions (motion-designer)
conform (finishing-editor)  ← depende de audio-mix   → conform_v1.mp4 desde originales
render-master (finishing-editor) ← conform, color-look, gfx-captions  [gate: versión final]
```

## Plantilla «overlay sobre corte editado» (`edit_mode: overlay_on_base`)
Cuando el material ya llega montado (`DeliverableSpec.base_asset`), no hay montaje ni conform:
```
copy-meta (social-strategist)       ← en paralelo desde el inicio
gfx-plan (motion-designer)          [gate: storyboard gfx]  → plan_v1.json + hoja de contacto
gfx-overlay (motion-designer)       ← depende de gfx-plan   → overlay_v1.mov (alfa) vía gfx.overlay
render-master (finishing-editor)    ← depende de gfx-overlay [gate: versión final] → render.master (sin NLE)
thumbnail (motion-designer)         ← depende de gfx-plan (opcional)
```
Criterios típicos:
- gfx-plan: "cada cue existe en transcript.json; 3 bloques con palabra de inicio; nada dentro de
  face_zone ni de la safe zone de la plataforma en la hoja de contacto"
- gfx-overlay: "overlay con alfa a la resolución de entrega de la plataforma y a los fps del master;
  duración = base ± 0.1 s"
- render-master: "base intacta (duración ± 0.1 s, sin recorte); resolución y fps del perfil de la plataforma
  (fps de la fuente, nunca por encima); bitrate entre min y max_bitrate_mbps; loudness ± 1 LU; true peak ≤ -1 dBTP"
Varias plataformas con la misma base: un overlay, un `render-master` por plataforma.
Con `overlay_assets` (un .ass/.srt que la persona subió con el vídeo: grafismo hecho fuera), cada
`render-master` lo cita por ruta en su objetivo o criterios y lo quema como overlay; no planifiques
subtítulos ni grafismo que lo dupliquen. Pasa antes su lint (`capabilities.lint_overlay`).
Con `resolve_session` (sesión interactiva de acabado) no planifiques la sesión: es una etapa de la
plataforma tras el grafo. `render-master` va sin `human_gate` (la sesión es la revisión final).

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
  - "Master a la resolución y fps del perfil de la plataforma en silver/{campaign}/{video_id}/{deliverable}/master_v1.mp4"
  - "Voz en off en bloques ≤ 30 s; error de palabras ≤ 5 % por bloque; duración total 30 s ± 2 s"
- **La duración en segundos solo la fija el montaje** (`edit-otio`). Lo que va después del picture lock
  (color, sonido, grafismo, conform, master) se mide contra «la duración del picture lock (OTIO aprobado)»:
  el montaje puede acabar en 38 s aunque el plan dijera 45, y un «45 s» copiado al master lo hace fallar. La
  plataforma reescribe esas cifras si se cuelan.
- No planifiques transcripción ni detección de escenas del material: la plataforma las deja en silver al
  empezar la campaña (`transcript.json`, `scenes.json` junto a cada proxy).
- `human_gate` en: picture lock, look de color (solo el primero si comparten look) y render final.
  Con voz en off generada, añade gate en `voiceover` del primer entregable (aprueba voz y tono una vez).
- Si dos entregables comparten montaje base (p.ej. Reels y Shorts), duplica la tarea con la variante;
  los grafos deben seguir siendo independientes para ejecutarse en paralelo.
- Devuelve exactamente un TaskGraph por deliverable_id del plan.
- **Marcas del entregable = tareas obligatorias** (ADR-0009; el sistema rechaza el grafo si falta una):
  | marca | tarea |
  |---|---|
  | `needs_voiceover` | `voiceover` (voice-artist) |
  | `needs_genai` | `genai-broll` (genai-artist) |
  | `needs_motion` / `needs_captions` | `gfx-captions` o `gfx-overlay` (motion-designer) |
  | `needs_grade_mix` (solo full_edit) | `color-look` (colorist) + `audio-mix` (sound-designer) |
  | `needs_thumbnail` | `thumbnail` |
  Sin `needs_grade_mix` en full_edit, color y sonido pueden ir igualmente si el plan lo justifica.
  `overlay_on_base` nunca lleva story-editor ni colorist.
- `intensity`: `light` = tareas cortas (ritmo, subtítulos); `medium` = lo normal; `full` = más variantes
  generativas, grafismo en todo el vídeo y criterios más exigentes. Cambia el alcance, no el grafo.
