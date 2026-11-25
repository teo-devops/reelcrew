# ADR-0006 · Grafismo como capa (`gfx.overlay`) y master sin NLE para bases ya montadas

Fecha: 2026-11-23 · Estado: aceptado

## Contexto
Parte del contenido llega **ya montado** por el talento (corte de móvil con subtítulos quemados) y solo
necesita motion graphics sincronizados a la voz (explainers A → B → C con contador 1/3-3/3). El flujo
completo (OTIO → conform en la NLE → master) es caro para eso: ocupa una workstation, recomprime la
base y obliga a borrar o rehacer los subtítulos del talento. El prototipo (reel-kit) demostró que un
overlay vectorial sincronizado por palabra, compuesto en una sola pasada, da el resultado aprobado.

## Decisión
1. **Capacidad nueva `gfx.overlay`**: un plan de cues (dato versionado en silver, `gfx/plan_v{n}.json`)
   se renderiza como **overlay con alfa** (QuickTime Animation `qtrle` por defecto: sin pérdidas, ~3 Mb/s,
   la NLE lo lee con transparencia; VP9 con alfa para previews web).
   - Proveedor `reelkit` (cola `studio-media`): cairo, determinista, plantillas en `workflows/reelkit/`.
   - Proveedor `hyperframes` (cola `gfx-html`, worker propio con Node 22 + Chromium): proyectos HTML/GSAP
     para intros, kinetic type, charts y bloques del registro. Solo se ofrece con `STUDIO_GFX_HTML_ENABLED`.
2. **`render.master` gana el proveedor `ffmpeg`** para entregables `edit_mode: overlay_on_base`: base
   intacta (bronze) + overlays (silver), **una sola compresión**, loudness y bitrate de la plataforma.
   Los entregables `full_edit` siguen renderizándose en la NLE; ahí el overlay entra como pista con alfa.
   *Modificado por ADR-0009: sin NLE habilitada, `full_edit` también se acaba con ffmpeg (conform desde
   originales + este mismo master con look).*
3. **`motion-designer` pasa al cluster** (cola `studio-agents`, MCP `medallion` + `capabilities`, sin MCP
   nativo de la NLE): su entregable es una capa, no una sesión en la workstation.
4. **Skills**: oficio neutral (`motion-graphics-overlay`, ampliaciones de `captions-and-safe-zones` y
   `social-pacing-hooks`); herramienta en `tool-reelkit` y `tool-hyperframes`. Las skills de terceros
   (HyperFrames Apache-2.0; ffmpeg-skill y watch MIT) van **vendorizadas y fijadas a un commit** dentro
   de su `tool-*/vendor/` con `vendor.lock.json` y licencia; nada se auto-actualiza.
5. **QA**: `check_master.py` mide bitrate mínimo (`min_bitrate_mbps` por plataforma) y, con la base,
   que quedó intacta y que los negros son heredados. Tests: regresión visual de la plantilla de
   referencia y que ningún fotograma pisa la cara ni la franja de subtítulos.

## Alternativas descartadas
- **Remotion** como segundo motor: solapa con HyperFrames y su licencia exige pago a partir de 4 personas.
- **Borrar subtítulos quemados y regenerarlos**: probado; deja restos donde el texto cruza ropa blanca y
  el talento lo rechazó. Doctrina: los subtítulos de la base se respetan.
- **video-use** (montaje directo a MP4): rompe la regla 6 (el montaje es OTIO).
- **HyperFrames en la imagen común**: Chromium y Node engordan todos los workers; va en `gfx-html`.

## Consecuencias
- La tarjeta de paneles aprobada (escala 0,62, y 182-530) entra ~45 px en la franja superior de UI de
  `instagram_reels` (220 px): QA lo trata como aviso; ajustable por plantilla (`overlay.k`, `overlay.top`).
- La imagen común compila pycairo (no hay wheels) e incluye fuentes Inter/DejaVu (+~60 MB).
- HyperFrames envía telemetría salvo `HYPERFRAMES_NO_TELEMETRY=1` (fijado en la imagen y el worker).
