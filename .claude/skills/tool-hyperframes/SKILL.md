---
name: tool-hyperframes
description: Cómo producir overlays HTML/GSAP con HyperFrames (proveedor hyperframes de gfx.overlay, cola gfx-html) - intros, lower thirds, kinetic type, charts y bloques del registro, exportados con fondo transparente. Incluye las skills upstream fijadas en vendor/.
---
# HyperFrames como segundo motor de overlays

Proveedor `hyperframes` de la capacidad `gfx.overlay`, ejecutado por el worker `gfx-html`
(Node 22 + Chromium + ffmpeg). Úsalo cuando la pieza pide algo que reelkit no tiene: transiciones del
registro (~450 bloques), kinetic type, charts animados, 3D ligero. Para diagramas sincronizados a la
voz del talento, reelkit sigue siendo el motor por defecto.

## Skills upstream (léelas desde aquí, versión fijada en `vendor.lock.json`)
- `vendor/hyperframes/SKILL.md` — LEE PRIMERO: contrato de render y bucle de trabajo.
  Para overlays sobre talking head: `vendor/hyperframes/references/overlays.md` y `captions.md`.
- `vendor/hyperframes-registry/SKILL.md` — antes de dibujar a mano cualquier efecto con nombre.
- `vendor/hyperframes-cli/SKILL.md` — `check`, `snapshot`, `render`.
- `vendor/media-use/SKILL.md` — música/SFX con herramientas locales libres (nada de pago sin pedirlo).
- `vendor/motion-doctrine/SKILL.md` y `vendor/captions-overlay/SKILL.md` — doctrina de movimiento y de
  subtítulos como overlay (coherente con `motion-graphics-overlay`).
Donde las skills upstream digan `<SKILLS>/hyperframes/...`, `<SKILLS>` es `tool-hyperframes/vendor`.

## Contrato en esta plataforma (prevalece sobre los valores por defecto upstream)
- Lienzo **1080×1920, 30 fps** (upstream crea 1920×1080 por defecto: cámbialo).
- **Raíz transparente**: el overlay va encima del vídeo base; nunca incluyas el vídeo base en el
  proyecto HyperFrames ni música si la pieza no la pide.
- Render con alfa: `npx hyperframes render --format mov` (o `webm`); nada de `--resolution 4k` (sin alfa).
- Colores, fuentes y tiempos del brand kit fijado, **solo** vía `var(--brand-color-*)`, `var(--brand-font-*)` y
  `var(--brand-motion-*)`: pasa `brand="<id>@<versión>"` a `render_overlay` y el worker copia `brand.css` y las
  tipografías al proyecto y lo enlaza desde `index.html` (`capabilities.brand_css` para verlo antes). Zonas de
  `motion-graphics-overlay` (cara, UI, subtítulos).
- El proyecto vive en `workflows/hyperframes/<plantilla>/` (plantilla aprobada) o se genera en el job;
  el overlay resultante va a `silver/{campaign}/{video_id}/{deliverable}/gfx/overlay_hf_v{n}.mov`.
- Telemetría desactivada: el worker define `HYPERFRAMES_NO_TELEMETRY=1`. No uses `auth login`,
  `share` ni `cloud render`: el render es local y el resultado entra al medallón.

## Cómo se pide
`capabilities.render_overlay(plan_path, branch, out_path, provider="hyperframes")` con un plan cuyo
`engine` sea `hyperframes` y `project_path` apunte a la plantilla. El master se compone igual que con
reelkit (`render_master_overlay`), y ambos overlays pueden combinarse en la misma pasada.
