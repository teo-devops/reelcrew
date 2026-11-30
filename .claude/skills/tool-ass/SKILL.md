---
name: tool-ass
description: Grafismo y subtítulos como ASS (Advanced SubStation Alpha) - importar un .ass hecho fuera, revisarlo con lint_overlay, generarlo con el motor `ass` desde el plan y quemarlo en el master con libass. Úsala cuando un vídeo trae un .ass/.srt o cuando el grafismo deba ser subtítulo palabra a palabra con pastillas por capítulo.
---
# Proveedor: ASS (libass)

## Overlay hecho fuera (`overlay_assets` del entregable)
1. `capabilities.lint_overlay(overlay_path, platform, branch, base_duration_s, spoken_cta)`. Los `problems`
   se arreglan antes del master (en el propio .ass: subir el texto por encima de la franja inferior, cambiar la
   fuente por una del kit…) o se explican en el gate. Los `warnings` se revisan.
2. `render_master_overlay(base_path, overlays=[{"path": "….ass", "start": 0}], …)`. libass escala su
   PlayRes a la resolución de entrega. No añadas subtítulos propios encima: el .ass ya los trae (regla 10).

## Generarlo (motor `ass` de gfx.overlay)
1. Transcripción del conform y `analyze_transcript` (semantics.json al lado).
2. `plan_overlay(...)`: con semantics.json, el plan ya trae términos, grafía canónica, capítulos y CTA.
3. `render_overlay(plan_path, branch, out_path="….ass", provider="ass", platform=…)`: subtítulo palabra a
   palabra (la activa opaca y el resto translúcido), color por clase (técnico, local, negativo, positivo, con
   colores del kit), una pastilla por capítulo bajo la cabecera de la app y el CTA hablado al final. Sale ya
   revisado por el lint.
4. El master lo quema como cualquier overlay.

## Reglas
- La franja de subtítulos y las pastillas quedan fuera de `safe_zone` (referencia 1080, escalada a la entrega).
- Solo fuentes del kit o instaladas en la imagen (Inter, DejaVu, Montserrat).
- El CTA rotulado es el hablado; los nombres, en su grafía canónica (`entities`).
