---
name: brand-identity
description: Oficio de identidad de marca en piezas audiovisuales - brand kits versionados, roles de color, contraste medido, tipografías con licencia, logos, voz y estilo de generación de la marca, e intercambio en W3C Design Tokens. Úsala siempre que una pieza lleve marca (grafismo, miniaturas, generación, QA de marca).
---
# Identidad de marca (oficio)

## 1. Qué kit y qué versión
- La campaña fija **kit y versión** (`brand` + `brand_version` del brief). Usa siempre ese par: lo ya
  renderizado no debe cambiar porque el kit evolucione. Léelo con `capabilities.brand_kits(kit_id, version)`.
- `brand: default` = sin kit propio: no inventes una marca; usa un estilo neutro y dilo en el resumen.
- Si un entregable necesita algo que el kit no tiene (un logo en otra variante, un color de estado),
  bloquéalo y pídelo: los kits se editan y publican en la web (Marca), nunca a mano en el lago.

## 2. Roles de color (significado fijo)
| Rol | Uso |
|---|---|
| `accent_tech` | acento principal: conceptos, bordes activos, contador |
| `accent_local` | acento secundario: expresiones, CTA, avisos |
| `text` / `muted` | texto y texto secundario sobre fondo oscuro |
| `ink` / `card` | fondo y superficie de tarjetas |
| `ok` / `error` | solo estados (correcto / error), siempre con icono o texto además del color |
Los roles extra del kit se usan solo con el significado que indique su nombre o descripción.

## 3. Contraste y daltonismo (medido, no a ojo)
- El kit trae `checks`: contraste WCAG 2.1 de cada pareja texto/fondo y distancia ok/error con
  deuteranopía y protanopía. Texto normal ≥ 4.5:1; texto grande, iconos y acentos ≥ 3:1.
- Si una pareja no llega, no la uses para texto pequeño: cambia de fondo, sube el tamaño o avisa en el
  resumen. No retoques los colores del kit.

## 4. Tipografías y logos
- Solo las familias del kit por rol (`display`, `heading`, `body`, `mono`). Si el kit trae ficheros
  (`font_files`), son los que tienen licencia comprobada (OFL/Apache o subidos con licencia).
- Logos: solo los del kit, en su variante (`primary`, `mono`, `on-dark`…), sin deformar ni recolorear.
  Sin logos de terceros: las marcas mencionadas aparecen como texto.

## 5. Más allá de lo visual
- `audio.voice_id`: voz de la marca por defecto para locuciones (con consentimiento en la biblioteca).
- `audio.music_lufs`: nivel de música si la marca lo fija (si no, el de la plataforma).
- `generation.prompt_prefix` / `negative_prompt`: se anteponen a todo prompt de imagen o vídeo de la marca.
- `consistency_anchors`: reglas que no cambian nunca (posición del logo, tratamiento de color…). Compruébalas
  en la hoja de contacto antes del render final.

## 6. Intercambio
El formato de intercambio es **W3C Design Tokens (DTCG)**: el kit se exporta como `tokens.json` y se importa
desde tokens, una URL pública o variables de herramientas de diseño. Para plantillas HTML existe
`brand.css` con variables `--brand-color-*`, `--brand-font-*` y `--brand-motion-*`: úsalas, nunca valores
copiados a mano.
