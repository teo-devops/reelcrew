---
name: tool-reelkit
description: Cómo producir un overlay de motion graphics con el motor reelkit (cairo, determinista) - plantillas workflows/reelkit, plan de cues desde la transcripción de silver, hoja de contacto y render con alfa vía la capacidad gfx.overlay. Úsala junto a motion-graphics-overlay.
---
# reelkit: overlays sincronizados a la voz

Motor por defecto de `gfx.overlay` (proveedor `reelkit`, cola `studio-media`). Compone en coordenadas
1080×1920 y dibuja vectorial a la resolución de entrega (sin reescalar píxeles), determinista (mismo plan →
mismos píxeles) y rápido.

## Plantillas
`workflows/reelkit/<plantilla>/`: `manifest.yaml` (parámetros tipados) + `panels.py` (un panel por
bloque). Lista con `capabilities.list_overlay_templates()`. Plantillas aprobadas:
- `a-b-c-explainer`: gancho A → B → C, tres paneles genéricos (título + puntos), contador y cierre.
- `llm-agent-harness`: el episodio de referencia (diagramas LLM / AGENT / HARNESS).
Una plantilla nueva = carpeta nueva revisada en PR (como las de generación). No edites `panels.py`
desde un job: rellena parámetros.

## Flujo
1. **Plan** — `capabilities.plan_overlay(template, params, transcript_path, branch, out_path)`
   - `transcript_path`: `silver/{project}/{asset_id}/transcript.json` del vídeo base.
   - `params`: los del manifest (`hook`, `blocks[].start.word`, `close_card`, `cues`, `glossary`…).
   - `out_path`: `silver/{campaign}/{video_id}/{deliverable}/gfx/plan_v{n}.json`.
   - Devuelve segmentos y cues con su segundo; un cue sin palabra falla con «no encuentro la palabra X».
2. **Hoja de contacto** — `capabilities.overlay_stills(plan_path, base_path, times, branch, out_path)`
   → PNG con un fotograma por tiempo sobre el vídeo base. Es lo que se revisa en el gate de storyboard.
3. **Render** — `capabilities.render_overlay(plan_path, branch, out_path, format="mov", platform=…, fps=…)`:
   `platform` dibuja a su resolución de entrega (Instagram 1440×2560; vectorial, el texto sale nítido) y `fps`
   debe ser el del master (el de la fuente: 60 si se grabó a 60). Sin ellos sale a 1080×1920 y 30 fps, y el
   master lo reescala.
   → capacidad `gfx.overlay` → `overlay_v{n}.mov` (ProRes 4444 con alfa) en silver.
4. **Master** (lo lanza `finishing-editor`) — `capabilities.render_master_overlay(base_path, overlays,
   platform, out_path, branch)` → proveedor `ffmpeg` de `render.master`: base intacta + overlays, una
   sola compresión, loudness de la plataforma.

## Ajustes por plantilla
- `overlay.k` (escala de la tarjeta, 0,62) y `overlay.top` (182 px): súbelos/bájalos si cambia el
  encuadre; compruébalo en la hoja de contacto.
- `glossary`: correcciones de la transcripción (`fixes`, `seq_fixes`, `cond_fixes`) — nombres propios
  y errores de Whisper (p. ej. «una gente» → «un agente»): corrigen a la vez paneles, subtítulos y SRT.
- `cuts`: los segundos de cada corte del montaje. **Salen solos** del OTIO del entregable (el más reciente, o
  el que pases en `otio_path`): `plan_overlay` devuelve `cuts_from` y `cuts` para que lo compruebes. Pásalos a
  mano solo para forzar otros. Sin ellos un subtítulo puede juntar la última palabra de un plano con la
  primera del siguiente («para Sígueme»).
- `captions: {burn: true}`: quema los subtítulos (los golpes del plan, con `[k:]` en el acento técnico y
  `[c:]` en el local) en la franja `subtitle_band` del kit. Actívalo cuando el vídeo pide subtítulos
  (`needs_captions`) y la base NO los trae quemados (montaje nuevo). Con `overlay_on_base` y subtítulos
  del talento, déjalo apagado. Compruébalo en la hoja de contacto: deben verse en la franja.
- Colores, fuentes y tiempos: del brand kit `config/brand/<marca>.yaml` (`params.brand`).
