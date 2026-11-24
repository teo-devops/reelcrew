---
name: platform-specs-qa
description: QA técnico, creativo y de marca de un master contra la spec de plataforma, el brief y el brand kit. Úsala antes de promover cualquier entregable a gold.
---
# QA de entregables

## 1. Técnico (automático, ver `scripts/check_master.py`)
```bash
python .claude/skills/platform-specs-qa/scripts/check_master.py master.mp4 tiktok
# entregable overlay_on_base: pasa también la base para comprobar que quedó intacta
python .claude/skills/platform-specs-qa/scripts/check_master.py master.mp4 instagram_reels base.mp4
```
Resolución · fps · duración · codec · loudness integrado · true peak · frames negros · bitrate mínimo
(`min_bitrate_mbps`) · base intacta (si se pasa la base; los negros heredados de la base no cuentan).

## 2. Creativo
- Hook en 0-3 s presente y coherente con el plan.
- Beats del plan reconocibles; payoff antes del 80 %; CTA.
- Sin cortes con salto de audio, frames negros o flashes no intencionados.

## 3. Marca y legal
- Logos, tipografías y colores del brand kit. Claims verificados en el brief.
- Música con licencia registrada. Sin personas/logos de terceros no autorizados.

## 4. Subtítulos y gráficos
- Dentro de safe zone; ortografía revisada; sincronía.
- Overlays: criterios de `motion-graphics-overlay` (nada sobre la cara ni los subtítulos de la base,
  cada estado en su palabra). Si el grafismo invade la franja superior de UI de la plataforma, es un
  aviso (no bloqueante) salvo que tape texto de la UI.

## Formato del informe
`passed` = true solo sin issues bloqueantes. Cada `blocking_issue`:
`"[rol] qué falla @ timecode → cómo arreglarlo"`, p.ej.
`"[sound-designer] loudness -18.2 LUFS (objetivo -14±1) → subir ganancia master y re-limitar"`.

`retry_tasks` = ids de las tareas del grafo que hay que rehacer para resolver los bloqueos, y nada más.
Solo se vuelven a ejecutar esas tareas: no pongas una tarea "por si acaso", porque cuesta tiempo y dinero.
Si el fallo está en el master pero viene de una tarea anterior (p. ej. el loudness de la mezcla), pon la
tarea que lo origina. Vacío solo si no sabes atribuirlo: entonces se rehacen todas las tareas hoja.
