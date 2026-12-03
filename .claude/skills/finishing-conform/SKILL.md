---
name: finishing-conform
description: Acabado - conformar el timeline OTIO aprobado (sin NLE en el cluster, o en la NLE si está habilitada), integrar color, sonido y grafismo, y renderizar masters por plataforma. Úsala para conform, versiones finales y renders.
---
# Acabado: conform → integración → master

Dos caminos, según la instalación (ADR-0009). Mira el proveedor que devuelve el job o `list_capabilities`:
- **Sin NLE (por defecto, en el cluster)** → sección «Acabado sin NLE».
- **Con NLE (la NLE de acabado habilitada)** → secciones 1-3.

## Acabado sin NLE
1. Espera a `audio-mix`: el sound-designer deja el OTIO final `timeline_mix_v{n}.otio` (voz, música y
   ganancias en las pistas de audio). Si no hay audio-mix, usa el OTIO aprobado del montaje.
2. `capabilities.conform_timeline(otio_path, branch, platform,
   out_path=silver/{campaign}/{video_id}/{deliverable_id}/conform_v{n}.mp4)` → intermedio desde los ORIGINALES con el
   audio mezclado. Comprueba duración = la del OTIO (± 0.1 s).
3. `capabilities.render_master_overlay(base_path=<conform>, overlays=<overlays del motion-designer>,
   platform, out_path=silver/{campaign}/{video_id}/{deliverable_id}/master_v{n}.mp4, branch,
   look_path=silver/{campaign}/{video_id}/{deliverable_id}/look_v{n}.json)` → color, grafismo y loudness en una sola
   compresión. Sin look del colorist, omite `look_path`.
4. Mide con `medallion.check_against_platform`. Cada render es una versión nueva.

## 1. Conform (capacidad `timeline.conform`, con NLE)
`capabilities.conform_timeline(otio_path, branch, nle_project={campaign_id},
timeline_name={deliverable_id}_{platform}_v{n}, platform)`
- Enlaza los ORIGINALES (bronze) por defecto, no los proxies.
- Nombre de timeline versionado; si existe, sube la versión, no sobrescribas.
- Comprueba en el resultado: nº de media enlazada = nº de clips del OTIO y duración idéntica.

## 2. Integración
Color, audio y grafismo los hacen sus roles sobre la timeline conformada (en paralelo).
Tú verificas que sus resultados están aplicados antes de renderizar.

## 3. Master (capacidad `render.master`)
`capabilities.render_master(nle_project, timeline_name, platform,
out_path=silver/{campaign}/{video_id}/{deliverable_id}/master_v{n}.mp4, branch)`
- Mide el resultado con `medallion.check_against_platform` (descárgalo si hace falta).
- Si algo no cumple, corrige y renderiza `v{n+1}`. Nunca subas a gold: eso lo hace el pipeline tras QA.

## Jobs
Los jobs pueden tardar o esperar a que haya una estación libre. Si una tool devuelve un job id sin
resultado, consulta con `capabilities.get_job`; **no lances el mismo job dos veces**.
