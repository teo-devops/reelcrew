---
name: tool-davinci-resolve
description: Detalles de ejecución en DaVinci Resolve Studio como NLE de acabado - proyecto por entregable, timelines conformadas, nodos de color, buses de Fairlight, render sin presets manuales y la sesión interactiva (MCP oficial). Úsala cuando trabajes sobre Resolve vía su MCP nativo.
---
# Proveedor: DaVinci Resolve Studio

Las operaciones de pipeline (conform desde OTIO y render) son capacidades deterministas
(`capabilities.conform_timeline`, `capabilities.render_master`). Usa el MCP `davinci-resolve` solo
para el trabajo creativo fino sobre la timeline ya conformada.

## Requisitos de la workstation
- Resolve **Studio** 21.1+ abierto, `Preferences > System > General > External scripting using: Local`.
  La versión gratuita no tiene scripting externo ni MCP: con ella, nada de esto funciona.
- MCP oficial: `File › Setup AI Assistants` lo instala (`/opt/resolve/bin/ResolveMCP` en Linux;
  `STUDIO_RESOLVE_MCP_COMMAND` si está en otro sitio). Solo local.
- Workers: `make resolve-jobs` (conform, render y sesión, 1 a la vez) y, si hay agentes de acabado en la NLE,
  `make resolve-edge` (aparte: un agente largo ya no bloquea los jobs).
- Guarda el proyecto tras cada cambio; un diálogo modal abierto bloquea el scripting.

## Convenciones
- Proyecto = `{campaign_id}__{deliverable_id}` (uno por entregable: la cadencia y la resolución se fijan al
  importar). Timeline de sesión = `{deliverable_id}_sesion_r{n}`.
- Timeline a los fps del montaje (los de la fuente) y a 2160×3840 si todo el material llega a 2160 de ancho; si
  no, a la resolución de entrega.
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

## Render (sin presets manuales)
Resolve renderiza un **intermedio** (`mov`, el primero disponible de DNxHR HQX / ProRes 422 HQ / DNxHR HQ según
`GetRenderCodecs`, audio PCM 24 bit) y el master de entrega lo hace `render.master` (ffmpeg) desde él: mismo
perfil de `platforms.yaml`, misma medida (`spec_check`) y el grafismo como capa. Así no dependemos del H.264 de
Resolve en Linux ni de presets por estación. Un preset `SOCIAL_{platform}` solo se usa si se pide explícitamente.

## Sesión interactiva (ADR-0010)
- La prepara `prepare_resolve_session`: timeline desde el OTIO con originales, look del colorist como CDL en el
  nodo 1 (y su LUT), página Color. Aproximación del look: contraste/brillo → slope/offset con pivote 0,5,
  gamma → power, saturación → Saturation, balance por zonas → slope/power/offset por canal. `selective` no tiene
  CDL: se rehace con un cualificador HSL.
- La abre la persona con `make resolve-session CAMPAIGN=… DELIVERABLE=…` (Claude Code con el agente
  `interactive-finisher` y `.mcp.resolve.json`).
- Si alguien está renderizando a mano, el render de la sesión espera (`IsRenderingInProgress`) en vez de pisarlo.
