---
name: motion-graphics-overlay
description: Grafismo animado como capa (overlay) sincronizada con la voz sobre un vídeo ya montado - cues por palabra, bloques 1/3-3/3, tarjeta resumen, movimiento y zonas protegidas. Úsala para planificar, producir o revisar overlays de vídeo social.
---
# Motion graphics como overlay sincronizado a la voz

El overlay es una **capa encima del film**, nunca una edición del film: el vídeo base y su audio no se
recortan, no se reescalan dentro del encuadre y no se tapan los subtítulos que ya traiga quemados.
El entregable es un overlay con canal alfa en silver + su `cues_v{n}.json`; el master lo compone otra tarea.

## 1. Cues: cada animación cuelga de una palabra
- Lee `transcript.json` de silver (tiempos por palabra). Ningún cue a ojo: cada uno es
  `{nombre: {word, after, offset}}` y debe existir en la transcripción (si no, corrige el glosario).
- Estructura típica de explainer corto: **gancho** (badge A → B → C) · **1/3 · 2/3 · 3/3** (un panel
  por concepto, contador visible) · **cierre** (tarjeta resumen en una línea + CTA guardar/seguir).
- La palabra que abre cada bloque es su `start`; el panel entra 100 ms antes (anticipación).
- Un elemento nuevo por golpe de voz; si coinciden dos, escalona 300-450 ms.
- Nombres propios y jerga: corrígelos en el glosario de la campaña, no en el overlay.

## 2. Movimiento (estándar)
| Patrón | Duración | Curva |
|---|---|---|
| Entrada pop (chips, etiquetas, nodos) | 160-200 ms | back-out (overshoot 1,25), escala 0,6 → 1 |
| Cambio de panel | 180 ms | ease-out cúbica, desplazamiento ±90 px |
| Contador 1/3 → 3/3 | 180 ms | ease-out, desliza 50 px |
| Marco / énfasis | 200 ms · pulso 500 ms | ease-out · lineal con desvanecido |
| Bucles (acción → resultado) | 1,4 s por ciclo | ease-in-out |

- Lo que entra se queda hasta que cambia el bloque: se construye, no se reemplaza.
- Los estados cambian de color, no de sitio (pregunta = acento cálido, correcto = verde, error = rojo).
- Prohibido: shakes, giros, zooms > 6 %, mover el vídeo base.

## 3. Zonas protegidas (referencia 1080×1920; se escalan a la resolución de entrega)
- **Cara**: franja `face_zone` de la plantilla (por defecto y 545-1345): ningún elemento la cruza.
- **UI de la plataforma**: `platform_spec.safe_zone` (top/bottom/right px).
- **Subtítulos**: franja de subtítulos de la base (≈ y 1380-1560). Si la base trae subtítulos quemados,
  el overlay no los tapa ni los duplica.
- La tarjeta de gráficos vive en la pared, sobre la cabeza (por defecto y 182-530, escala 0,62).

## 4. Marca
Solo colores, tipografías e iconos del brand kit **fijado en el brief** (`brand` + `brand_version`; léelo con
`capabilities.brand_kits` y pásalo como `params.brand = "<id>@<versión>"` al plan). Skill `brand-identity`
para roles, contraste y logos. Dos acentos con
significado fijo (técnico / expresión local); verde y rojo solo para estados. Sin logos de terceros:
las marcas mencionadas aparecen como texto en chips.

## 5. Verificación antes del render final
- Hoja de contacto con un fotograma por cue importante: nada toca cara, UI ni subtítulos; todo legible
  a tamaño móvil; cada estado aparece en su palabra.
- Overlay: misma duración que la base ± 0,1 s, a la resolución de entrega de la plataforma (diseñado en la
  referencia 1080×1920), a los fps del master (los de la fuente), con alfa.
- Reporta en `summary`: plantilla y versión, cues con su palabra y segundo, rutas de overlay y hoja.

## Desde la transcripción (ADR-0011)
Antes de planificar: transcripción del conform y `capabilities.analyze_transcript` (semantics.json). Con ella,
`plan_overlay` colorea los términos por clase, escribe los nombres en su grafía canónica y lleva los capítulos.
Para subtítulo palabra a palabra con pastillas por capítulo, motor `ass` (skill `tool-ass`). Si el vídeo trae un
.ass/.srt hecho fuera (`overlay_assets`), no lo dupliques: revísalo con `lint_overlay` y quémalo como overlay.
