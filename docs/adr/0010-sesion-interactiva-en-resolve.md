# ADR-0010 · Sesión interactiva de acabado en DaVinci Resolve

Fecha: 2026-11-30 · Estado: aceptado (sin E2E con Resolve Studio todavía) · Amplía: ADR-0009

## Contexto
- Desde ADR-0009 el acabado sale sin NLE: conform, look, loudness y master en ffmpeg. Es reproducible, pero el
  ajuste fino de color y mezcla a ojo, con una persona delante, no tenía cauce.
- Resolve Studio 21.1 trae un MCP oficial (`File › Setup AI Assistants`) y, desde 21.1, el scripting externo
  solo funciona en Studio.
- El adaptador de Resolve fijaba la cadencia a 30 fps, usaba un proyecto por campaña (y la cadencia de un
  proyecto se fija al importar), dependía de presets de render creados a mano, y compartía con los agentes el
  único hueco de la cola `resolve-edge`, así que se bloqueaban entre sí.

## Decisión
1. **Marca por vídeo** `treatments.resolve_session` («Terminar en Resolve conmigo»). Solo aplica a montajes
   nuevos (la base subida no se toca) y solo si la instalación tiene estación (`resolve_session_enabled`). En
   otro caso se ignora y se anota en los riesgos del plan. Con la marca, la tarea `render-master` pierde su
   gate humano, porque la sesión es la revisión final (`normalize_graph`).
2. **Etapa propia del `DeliverableWorkflow`**, entre el grafo de producción y el QA, y no una tarea del
   productor: el LLM no la puede quitar. Va tras `workflow.patched("resolve-session")`, así que los historiales
   anteriores se reproducen igual.
   - `prepare_resolve_session` (cola `resolve-jobs`). Crea el proyecto `{campaña}__{entregable}` con una
     timeline desde el OTIO y los originales: a los fps del montaje, y a 2160×3840 si todo el material llega a
     2160 de ancho. Traslada el look del colorist a CDL y LUT en el nodo 1 y abre la página Color. Si la
     estación no responde en 30 min, se sigue con el master ffmpeg.
   - Gate `resolve-session` en la web, con proyecto, timeline, comando y caducidad de 48 h. «Renderizar desde
     Resolve» lo aprueba. «Seguir sin Resolve» envía la acción `skip`. Si caduca, se usa el master ffmpeg.
   - Al aprobar, `render_resolve_session` renderiza un **intermedio** (el primero disponible de DNxHR HQX,
     ProRes 422 HQ o DNxHR HQ según `GetRenderCodecs`, con audio PCM 24 bit). El master lo hace
     `render_master_ffmpeg` desde ese intermedio, con los overlays de la receta del master anterior. Así sale
     con el mismo perfil, la misma medida (`spec_check`) y el grafismo como capa. Se llama
     `master_v{n+1}.mp4`, de modo que el QA, el paquete de publicación y la web lo cogen sin cambios. Si no
     cumple, se abre otra sesión con las cifras (hasta `MAX_REVISIONS`).
3. **La sesión**: `make resolve-session CAMPAIGN=… DELIVERABLE=…` abre el proyecto en Resolve y lanza Claude
   Code con el agente `interactive-finisher` y `.mcp.resolve.json`, que carga el MCP oficial, `studio`,
   `medallion` (rol `interactive-finisher`, con escritura en silver) y `capabilities`. El agente aplica lo que
   pide la persona, lo registra en `…/finishing-session/session_r{n}.json` con fotogramas de antes y después,
   y solo aprueba o salta el gate cuando ella lo dice.
4. **Colas separadas**: `resolve-jobs` para los jobs deterministas (sin exigir el MCP, 1 a la vez) y
   `resolve-edge` para los agentes. `timeline.conform` y `render.master` con el proveedor `resolve` van a
   `resolve-jobs`. Sin preset explícito, `render_resolve` también pasa por intermedio y ffmpeg.
5. El rol y su skill de oficio no nombran la aplicación (regla 5). Lo específico de Resolve vive en
   `tool-davinci-resolve`.

## Consecuencias
- Nada de esto bloquea un entregable. Si la estación está apagada, si nadie llega o si alguien dice «Seguir
  sin Resolve», se entrega el master ffmpeg, que ya existe.
- El look se traslada de forma aproximada: la CDL no reproduce `selective`. Queda anotado para la sesión,
  donde se rehace con un cualificador HSL.
- No depende del H.264 de Resolve en Linux ni de presets por estación. A cambio, hay un intermedio grande
  por revisión en silver.
- Si alguien está renderizando a mano, el render de la sesión espera (`IsRenderingInProgress`) en vez de
  pisarlo. Un diálogo modal abierto en Resolve sigue bloqueando el scripting: es un riesgo conocido.
- **Pendiente**: E2E con Resolve Studio. La estación de desarrollo tiene la versión gratuita 21.2, sin
  scripting externo ni ResolveMCP. Los nombres de códec y el traslado CDL/LUT están probados solo contra la
  API documentada (`DaVinciResolveScript.pyi` de 21.2) y contra un Resolve falso.
