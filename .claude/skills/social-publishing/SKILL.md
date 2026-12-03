---
name: social-publishing
description: Paquete de publicación por red - qué variante subir (resolución, fps, peso), por qué, cómo subirla sin que la red la recomprima de más y cómo leer publish.json. Úsala al revisar o explicar un entregable listo para publicar, o cuando alguien pregunte qué fichero subir.
---
# Paquete de publicación

La plataforma lo fabrica sola tras el QA (no es una tarea del plan): `silver/{campaña}/{video}/{entregable}/publish/`
con una variante por perfil de la red (`config/platforms.yaml` → `publish.variants`) y `publish.json`.

## Qué hay en `publish.json`
- `variants[]`: `id`, `profile`, medidas REALES (resolución, fps, códec, Mb/s, MB), `problems` (de
  `spec_check`; vacío = cumple), `why` (para qué sirve) o `skipped` (por qué no se fabricó).
- `recommended`: la variante a subir. Nunca es una con problemas.
- `guide`: pasos de subida de esa red. `copy`: el copy del entregable (`copy*.json`).
- La variante del perfil principal ES el master aprobado por QA; las demás se re-componen desde la misma
  base y overlays (una sola compresión cada una), nunca recomprimiendo el master.

## Criterios de oficio
- **Resolución**: la mayor que la red reproduce (en verticales, a menudo 2K); por encima solo pesa más y se
  reescala en la red. El archivo a resolución completa es para reeditar, no para subir.
- **fps**: los de la grabación. Subir los fps no añade movimiento; bajarlos (60 → 30) solo para aligerar.
- **Rango dinámico**: SDR salvo que se grabase en HDR y la red lo publique como HDR desde su app.
- **Transporte**: el fichero viaja como archivo. Enviarlo como vídeo por mensajería lo recomprime.
- **Audio**: −14 LUFS y true peak ≤ −1 dBTP. Un pico por encima de 0 distorsiona al recodificar en la red.
- Recomienda la variante ligera cuando la subida sea lenta o el vídeo tenga poco movimiento.

## Al explicarlo a una persona
Una tabla (fichero · resolución · fps · códec · peso), cuál subir y por qué en una frase, y la guía de la
red. Si una variante tiene problemas, dilo con la cifra medida; no la recomiendes.
