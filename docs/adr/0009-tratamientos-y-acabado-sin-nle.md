# ADR-0009 · Tratamientos por vídeo, acabado sin NLE y vídeo generado en la GPU propia

Fecha: 2026-11-25 · Estado: aceptado · Modifica: ADR-0006 (punto 3: `full_edit` ya no exige la NLE)

## Contexto
- El caso de uso más frecuente es «subo mis vídeos y la plataforma los rehace con IA»: cortes, subtítulos,
  gráficos y animaciones, voz, planos generados, portada, color y sonido, más o menos según la campaña.
  Qué se hacía a cada vídeo lo decidía solo la dirección creativa (LLM) con `needs_*` y `edit_mode`; el
  brief no podía pedirlo y nada comprobaba que se hiciera.
- Remontar exigía DaVinci Resolve: conform, color, sonido y master iban a la cola `resolve-edge`. Sin una
  workstation con Resolve, cualquier campaña con cortes se quedaba parada.
- No había ninguna plantilla de vídeo aprobada (solo imagen y voz) y la GPU del estudio es modesta (8 GB).

## Decisión
1. **Tratamientos por vídeo** (`VideoTopic.treatments`): montaje (`auto` / `new_edit` / `keep_edit`),
   subtítulos, gráficos y animaciones, voz en off, planos IA, imágenes y portada, color y sonido, e
   intensidad (`light` / `medium` / `full`). Lo marcado es obligatorio; lo demás lo decide la IA.
   - Se impone en código tras el plan creativo (`orchestrator/treatments.apply_treatments`) y se comprueba
     en el plan de producción (`graph_problems`: cada marca necesita su tarea; una base que se mantiene no
     lleva montaje ni color). `keep_edit` exige un vídeo subido.
   - `DeliverableSpec` gana `needs_captions`, `needs_thumbnail`, `needs_grade_mix` e `intensity`.
2. **Acabado sin NLE por defecto** (`STUDIO_RESOLVE_ENABLED=false`):
   - `timeline.conform` · ffmpeg: intermedio desde los ORIGINALES con las pistas de audio del OTIO
     mezcladas (voz, música, ganancias en `metadata.studio.gain_db`).
   - `render.master` · ffmpeg: base + overlays con alfa + `look` del colorista (LUT `.cube` y/o `eq`
     acotado) + loudness de la plataforma en dos pasadas.
   - Colorista, sonido y acabado corren en `studio-agents` (`fallback_queue`); entregan `look_v{n}.json` y
     `timeline_mix_v{n}.otio`. Con Resolve habilitado, todo vuelve a la workstation como antes.
3. **Vídeo generado en la GPU propia** con LTX-Video 2B (nodos core de ComfyUI): `ltx_i2v` y `ltx_t2v`,
   por defecto para 8 GB (512x768, ~4 s). Capacidad `media.frame` para sacar fotogramas del material y
   rehacer planos a partir de ellos.

## Consecuencias
- La plataforma produce de punta a punta en un cluster sin workstations; Resolve queda para el acabado
  fino cuando exista.
- El color sin NLE es global por entregable (LUT/eq), no plano a plano; la mezcla es por ganancias, sin
  procesado de diálogo. Es suficiente para redes; para piezas exigentes, Resolve.
- Los clips LTX de 8 GB son cortos y de calidad modesta; Higgsfield o RunPod siguen disponibles si la
  campaña los elige.
