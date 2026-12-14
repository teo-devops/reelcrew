# Modelo de negocio de ReelCrew

ReelCrew es **open source de verdad (Apache-2.0)**: todo lo necesario para que un equipo produzca vídeo
para redes en su propia infraestructura está en este repo y lo seguirá estando. El negocio vive en lo que
cuesta operar, adaptar y garantizar la plataforma, no en recortar el código. Ver [ADR-0013](adr/0013-reelcrew-nombre-licencia-y-modelo.md).

## Propuesta de valor
**Del brief al master por red, con un equipo de agentes y personas aprobando cada hito.**
Un brief entra; dirección, montaje, color, sonido, grafismo, voz, IA generativa, copy y QA lo convierten
en vídeos listos para Instagram, TikTok, YouTube o LinkedIn, con la media versionada (bronze → silver →
gold) y el montaje como dato (OpenTimelineIO). Sin NLE obligatoria, con la GPU propia por defecto.

| Para quién | Qué le duele hoy | Qué le da ReelCrew |
|---|---|---|
| Agencias y productoras de contenido social | Volumen alto de piezas por campaña y por red; márgenes que se van en horas de montaje y versiones | Un vídeo con N variantes por red desde un brief, con gates humanos y QA medido contra las specs |
| Equipos de marca in-house | Dependencia de proveedores, marca incoherente entre piezas | Brand kits como dato (colores, fuentes, movimiento) aplicados y validados en cada master |
| Creadores y estudios pequeños | Herramientas SaaS cerradas, caras por minuto y sin control de la media | Self-host gratis en una GPU propia; la media no sale de casa |
| Integradores y plataformas | Montar un pipeline agéntico de vídeo desde cero | Capacidades desacopladas (`gen.video`, `timeline.conform`, `render.master`…) y MCP para integrarlas |

## Ediciones y líneas de ingreso

| Línea | Qué es | Licencia | Cómo se cobra |
|---|---|---|---|
| **Community** | La plataforma completa: agentes, orquestación, medallion, web, despliegues (compose, kind, k8s) | Apache-2.0 | Gratis |
| **ReelCrew Cloud** | La misma plataforma gestionada: GPUs, colas, lakeFS, actualizaciones y copias | Servicio | Suscripción por espacio de trabajo + consumo (minutos renderizados, minutos de GPU, tokens de LLM al coste más margen) |
| **Packs de estudio** | Plantillas de grafismo, brand kits de partida, workflows de generación y voces con licencia de uso comercial | Licencia de contenido (no de código) | Pago único o incluidos en Cloud |
| **Implantación** | Despliegue on-prem o híbrido (k8s con GPU, Resolve, Kitsu), integración con su DAM y sus redes | Servicio profesional | Proyecto cerrado |
| **Soporte y SLA** | Canal privado, tiempos de respuesta, ayuda con actualizaciones y con nuevas specs de plataforma | Contrato | Anual |
| **Formación** | Cómo trabajar con un equipo de agentes: briefs, gates, revisión, plantillas propias | Servicio | Por sesión o por equipo |
| **GitHub Sponsors** | Sostiene el mantenimiento y el seguimiento de las specs de cada red | Patrocinio | Mensual |

Los precios concretos se fijan tras los primeros pilotos; las hipótesis a validar están abajo.

## Reglas que no se rompen
1. **Nada que una persona necesite para producir un vídeo va detrás de un pago.** Cloud vende operación,
   no funciones exclusivas.
2. Las specs de plataforma (`config/platforms.yaml`) y el QA son públicos y son los mismos en todas las
   ediciones: el dinero no cambia qué se considera un master válido.
3. La media del cliente es suya: Cloud permite exportar bronze/silver/gold y los OTIO en cualquier momento.
4. Lo que paga un cliente (un adaptador, un arreglo) vuelve al repo salvo que sea específico de su casa.

## Por qué Apache-2.0 y dónde está el foso
- **Adopción**: agencias e integradores pueden usarlo y extenderlo sin consultar a legal; la concesión
  de patentes del §3 protege a quien lo adopta.
- **El foso no es el código**: es la operación de GPUs y colas a escala, los packs de contenido curados,
  la experiencia de producción y la **marca**. Apache-2.0 no concede el uso del nombre (§6): un tercero
  puede ofrecer el software, pero no llamarlo «ReelCrew» ([TRADEMARKS](../TRADEMARKS.md)).
- **Contribuciones** con DCO (`Signed-off-by`), sin CLA: el proyecto no necesita relicenciar.

## Costes que hay que cubrir
| Coste | Quién lo paga |
|---|---|
| GPU de generación (propia, RunPod, Higgsfield) | Self-host: el usuario. Cloud: se repercute por consumo |
| Tokens de Claude (API, Bedrock, Vertex o suscripción) | Igual: el usuario o por consumo en Cloud |
| Almacenamiento de media (S3 + lakeFS) | Igual |
| Mantenimiento: specs de redes que cambian, proveedores nuevos, seguridad | Sponsors, soporte y margen de Cloud |

## Hipótesis a validar y métricas
| Hipótesis | Cómo se mide |
|---|---|
| Una agencia ahorra horas por pieza frente a su flujo actual | Horas por master en un piloto, antes y después |
| El self-host trae clientes de Cloud y de implantación | Instalaciones activas (`studio-doctor` opt-in) → conversaciones → contratos |
| Los packs se venden solos | Packs vendidos por instalación activa |
| La calidad pasa sin retoques | % de masters que pasan QA y la aprobación final a la primera |

## Hoja de ruta comercial
1. **Ahora**: repo preparado (Apache-2.0, NOTICE, marca, contribución, seguridad), privado.
2. **Publicación**: repo público, imágenes en GHCR, guía de instalación en 15 minutos, demo grabada.
3. **Pilotos**: 2-3 agencias con implantación guiada; fijar precios con datos reales.
4. **Cloud**: espacio de trabajo gestionado sobre el overlay `cloud` existente.
