# ADR-0013 · ReelCrew: nombre, licencia Apache-2.0 y modelo open source

Fecha: 2026-12-14 · Estado: aceptado

## Contexto
- «Studio Agents» describía cómo está hecho (agentes en un estudio), no para qué sirve: producir vídeo
  para redes sociales de principio a fin con un equipo de agentes.
- El proyecto se va a publicar como open source y necesita un modelo de negocio que no dependa de
  cerrar partes del código.
- El código era MIT con un único autor; el código de terceros copiado es MIT (openreel, pireel/ui,
  pixel-agents) y la skill vendorizada de HyperFrames es Apache-2.0. No hay código AGPL/GPL copiado.

## Decisión
1. **Nombre de producto: ReelCrew** («un equipo que hace reels»). Sin colisiones en PyPI y sin proyectos
   relevantes con ese nombre en GitHub (comprobado el 2026-12-14). Paquete Python `reelcrew`, web
   `reelcrew-web`, repo `teo-devops/reelcrew`.
2. **Los identificadores técnicos no cambian**: módulo `studio`, colas de Temporal (`studio-agents`,
   `studio-media`…), variables `STUDIO_*`, servidores MCP `studio`/`studio-ops`/…, CLI `studio-doctor`,
   namespace y nombres de imagen de k8s. Renombrarlos rompería instalaciones y workers en marcha, KEDA,
   `.mcp.json` de las personas y los tests, sin ganar nada para quien usa el producto.
3. **Licencia Apache-2.0** en lugar de MIT: igual de permisiva para adoptar, con concesión de patentes
   (§3) y sin licencia de marca (§6). `NOTICE` en la raíz; el texto MIT de terceros vive en
   `THIRD_PARTY_NOTICES.md`.
4. **Contribuciones con DCO**, sin CLA. **Marca** protegida por [TRADEMARKS](../../TRADEMARKS.md).
5. **Modelo open core sin funciones cerradas**: el negocio es operación gestionada, packs de contenido,
   implantación, soporte y patrocinio ([BUSINESS](../BUSINESS.md)).

## Consecuencias
- Un tercero puede ofrecer ReelCrew como servicio; no puede llamarlo ReelCrew. Se acepta: el foso es la
  operación, el contenido y la marca.
- Las imágenes se publican (públicas) como `ghcr.io/teo-devops/reelcrew`, `reelcrew-gfx-html` y `reelcrew-web`
  desde el 2026-12-14. Dentro de los manifiestos siguen con su nombre corto (`studio-agents`, `studio-web`…)
  y cada overlay las mapea en su `images:`; kind sigue construyendo `studio-*:kind` en local. Las antiguas
  `ghcr.io/teo-devops/studio-*` se quedan como están (públicas, sin nuevas versiones).
- Cambiar de opinión hacia una licencia más restrictiva sigue siendo posible solo para versiones futuras
  y mientras todas las contribuciones lo permitan; con DCO y Apache-2.0 eso exige el acuerdo de cada autor.
