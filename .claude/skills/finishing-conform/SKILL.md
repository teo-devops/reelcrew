---
name: finishing-conform
description: Acabado - conformar el timeline OTIO aprobado en la NLE, integrar color, sonido y grafismo, y renderizar masters por plataforma. Úsala para conform, versiones finales y renders.
---
# Acabado: conform → integración → master

## 1. Conform (capacidad `timeline.conform`)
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
out_path=silver/{campaign}/{deliverable_id}/master_v{n}.mp4, branch)`
- Mide el resultado con `medallion.check_against_platform` (descárgalo si hace falta).
- Si algo no cumple, corrige y renderiza `v{n+1}`. Nunca subas a gold: eso lo hace el pipeline tras QA.

## Jobs
Los jobs pueden tardar o esperar a que haya una estación libre. Si una tool devuelve un job id sin
resultado, consulta con `capabilities.get_job`; **no lances el mismo job dos veces**.
