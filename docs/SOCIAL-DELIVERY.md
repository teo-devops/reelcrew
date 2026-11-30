# Entrega a redes sociales

Qué sale de la plataforma para cada red, por qué, y cómo se comprueba. La fuente de verdad de los números es
`config/platforms.yaml`. La misma medida la usan el render (`render.master`), el QA determinista
(`qa_deliverable`), el script del agente QA (`platform-specs-qa/scripts/check_master.py`) y el MCP
`medallion.check_against_platform`. Todos llaman a `studio.platforms.spec_check`.

## Instagram Reels

| Perfil | Resolución | fps | Vídeo | Audio | Uso |
|---|---|---|---|---|---|
| `instagram_reels` | 1440×2560 (2K) | los de la fuente (23,976–60) | H.264 High 8 bit, 24 Mb/s (≤30 fps) / 36 Mb/s (>30), techo 45 | AAC 320k, −14 LUFS, TP ≤ −1 | **recomendado** |
| `instagram_reels_1080` | 1080×1920 | los de la fuente, como mucho 30 | H.264 High, 16 Mb/s, techo 25 | igual | subida lenta o poco movimiento |

- **2K y no 4K.** El blog oficial de creadores de Instagram recomienda exportar en 2K y 60 fps, porque Instagram
  da prioridad de reproducción hasta esa calidad. Un 4K vertical se reescala: solo tiene sentido como master
  de archivo. No hay ninguna prueba publicada que compare directamente un 2K con un 1080p ya subidos.
- **Los fps de la fuente, y nunca por encima.** Si la fuente es 60, sale a 60. Si es 24 (cine) o 30, sale a 24
  o 30: subir a 60 no añade movimiento, solo fotogramas duplicados y peso (`delivery_fps`). Si la fuente
  está por encima de lo que admite el perfil, se baja al admitido más cercano (60 → 30 en la variante ligera).
- **Suelo de bitrate.** Antes el master se codificaba en CRF 14 sin suelo: el grafismo plano bajaba de los
  10 Mb/s y la red lo recomprimía todavía más. Ahora se codifica en ABR al objetivo del perfil, con techo y
  GOP de 2 s.
- **SDR Rec.709.** Los originales de iPhone (HEVC 10 bit, HLG o Dolby Vision) se pasan por tone-map a SDR al
  conformar y al componer. Sin ese paso, un HDR mal etiquetado sale lavado o quemado. Para HDR de verdad hay
  que grabar en HDR y publicar desde la app (pendiente, fase 5).
- **Grafismo nítido.** El overlay se diseña en la referencia 1080×1920 (y las `safe_zone` también), pero se
  dibuja vectorialmente a la resolución de entrega: no se escalan píxeles.
- **Intermedio.** El conform sin NLE produce H.264 10 bit 4:2:2 casi sin pérdida (CRF 10) a la resolución
  de entrega. La única compresión de entrega es la del master.

### Medida de la primera campaña (antes de este cambio)

`cmp-6cfd95b48a`, `master_v3.mp4`: 1080×1920, 24 fps, H.264 High, **11,5 Mb/s**, −13,9 LUFS, TP −2,8 dBTP.
Cumplía la especificación de entonces, pero con poco margen de bitrate para el texto del overlay. Con el perfil
nuevo saldría a 1440×2560 y 24 fps a unos 24 Mb/s.

### Ejemplo con un original de iPhone (4K60 HEVC, 546 MB)

| Fichero | Resolución | fps | Códec | Peso |
|---|---|---|---|---|
| `instagram_2K60.mp4` | 1440×2560 | 60 | H.264 | 276 MB |
| `instagram_1080p30.mp4` | 1080×1920 | 30 | H.264 | 138 MB |
| original | 2160×3840 | 60 | HEVC | 546 MB |

### Al subirlo (para quien publica)

1. Desde el iPhone: exportar en 2K a los fps grabados, en HDR solo si se grabó en HDR. Mejor publicar
   directamente desde Edits, porque Instagram procesa antes esas subidas.
2. En Instagram, activar «Subir con la máxima calidad» en Perfil → ☰ → Tu app y contenido multimedia →
   Calidad de contenido multimedia.
3. Si el fichero sale de la plataforma hacia el móvil, enviarlo **como archivo** (Drive, o Telegram como
   documento). Enviado como vídeo de chat se recomprime.

## Otras redes

TikTok, YouTube Shorts, YouTube y LinkedIn mantienen sus perfiles en 1080p (4K en YouTube horizontal). Las
variantes por red, el paquete de publicación con su guía de subida y el master de archivo 4K son la fase 5.

## Fuentes

- Instagram Creators: cómo subir vídeos de alta calidad desde Edits (2K, HDR, 60 fps).
- Social Media Today: Edits, recorte y calidad.
- Digital Camera World: Edits graba en 4K y exporta sin marca de agua.
- Lilach Bullock: qué resolución exportar para Reels, y Reels borrosos tras subirlos.
- KineMaster: ajustes de exportación para Reels.
- Jasmine Alley: https://www.jasminealley.com/upload-high-quality-instagram-reels/
- Especificaciones de Reels: https://mallary.ai/blog/instagram-reel-resolution ·
  https://blog.lunabloomai.com/instagram-reels-specifications/ · https://www.vidulk.com/video-specs/instagram-reels
