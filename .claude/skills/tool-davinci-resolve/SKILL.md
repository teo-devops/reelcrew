---
name: tool-davinci-resolve
description: Detalles de ejecución en DaVinci Resolve Studio como NLE de acabado - proyecto, timelines conformadas, nodos de color, buses de Fairlight, Text+ y Fusion, presets de render. Úsala cuando trabajes sobre Resolve vía su MCP nativo.
---
# Proveedor: DaVinci Resolve Studio

Las operaciones de pipeline (conform desde OTIO y render) son capacidades deterministas
(`capabilities.conform_timeline`, `capabilities.render_master`). Usa el MCP `davinci-resolve` solo
para el trabajo creativo fino sobre la timeline ya conformada.

## Requisitos de la workstation
- Resolve **Studio** abierto, `Preferences > General > External scripting using: Local`.
- 1 tarea a la vez por estación (el worker ya lo garantiza). Guarda el proyecto al terminar.

## Convenciones
- Proyecto = `{campaign_id}`. Timeline = `{deliverable_id}_{platform}_v{n}`.
- Bins: `01_source`, `02_genai`, `03_music`, `04_gfx`.
- Formato de timeline = el de la plataforma (vertical nativo); lo fija el conform.

## Color (página Color)
- Color science: DaVinci YRGB Color Managed; timeline DaVinci Wide Gamut / Intermediate.
- Nodos por clip: `EXP` → `CONTR` → `SAT` → `SKIN` → `WIN`. Look en Timeline node o grupo `LOOK_{campaign}`.
- Stills de referencia en Gallery; exporta los héroes a silver.

## Audio (Fairlight)
Buses `DIA`, `MUS`, `SFX` → `MASTER`. Ducking con sidechain desde `DIA`. Limitador en `MASTER`.

## Grafismo (Text+ / Fusion)
Plantillas de títulos y subtítulos de marca guardadas en la Power Bin; respeta safe zones.

## Presets de render (crear una vez por estación, nombre `SOCIAL_{platform}`)
| Preset | Resolución | Codec | Bitrate | Audio |
|---|---|---|---|---|
| SOCIAL_tiktok | 1080x1920 | H.264 | 16 Mbps | AAC 320 kbps |
| SOCIAL_instagram_reels | 1080x1920 | H.264 | 20 Mbps | AAC 320 kbps |
| SOCIAL_youtube_shorts | 1080x1920 | H.264 | 25 Mbps | AAC 320 kbps |
| SOCIAL_youtube | 3840x2160 | H.264 | 60 Mbps | AAC 320 kbps |
| SOCIAL_linkedin | 1080x1080 | H.264 | 12 Mbps | AAC 256 kbps |
El render falla de forma explícita si el preset no existe en la estación.
