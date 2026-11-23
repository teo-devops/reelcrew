# Plantillas HyperFrames (capacidad `gfx.overlay`, proveedor `hyperframes`)

Una carpeta = un proyecto HyperFrames aprobado (`index.html`, `compositions/`, `assets/`) + `manifest.yaml`
(`engine: hyperframes`, `description`, `params`). Contrato de la plataforma (skill `tool-hyperframes`):
lienzo **1080×1920 a 30 fps**, **raíz transparente**, sin el vídeo base ni música salvo que se pida,
colores y fuentes del brand kit. Render: worker `gfx-html` → `overlay_hf_v{n}.mov` (alfa) en silver.

Para probar en local: `npx hyperframes check --json` y `npx hyperframes render --format mov` con
`HYPERFRAMES_NO_TELEMETRY=1`. Aún no hay plantillas aprobadas: la primera entra por PR.
