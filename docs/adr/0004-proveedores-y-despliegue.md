# ADR-0004 · Proveedores de generación en la nube y despliegue cloud / on-prem / híbrido

Fecha: 2026-11-19 · Estado: aceptado

## Contexto
La plataforma generaba solo con ComfyUI en GPU propia y asumía un único cluster. El estudio quiere:
- usar sus cuentas de **Higgsfield** como opción;
- tener **GPU en la nube** cuando la propia está ocupada;
- poder desplegar en **cloud, en servidores propios con GPU o en híbrido**;
- usar **servicios gestionados** y **Claude vía Bedrock o Vertex**.

## Decisión
1. **Más proveedores por capacidad**, sin tocar agentes ni skills de oficio: `comfy-remote`,
   `runpod-serverless` y `higgsfield` se suman a `comfy-local` en `gen.image` y `gen.video`.
   - Cada proveedor declara qué familia de plantillas entiende, si es de pago y qué ajustes necesita.
   - Si falta configuración, el proveedor no se ofrece.
2. **Elección por prioridad**: explícito > campaña > rol > plantilla > por defecto.
   - Higgsfield es una opción elegible y nunca el defecto (decisión de la persona: «opción elegible»).
   - Ningún proveedor de pago es el defecto. La única excepción automática es el desborde a RunPod, y
     solo si se ha configurado con sus claves.
3. **La ruta se fija en el historial** (local activity `route_capability`). Cambiar la configuración o las
   credenciales no altera jobs en curso.
4. **Desborde a GPU en la nube**: si la cola propia no arranca el job en `after_s`, se ejecuta en
   RunPod Serverless con la misma plantilla de ComfyUI.
5. **Plantillas lógicas** con una implementación por familia (`workflows/comfyui`, `workflows/higgsfield`).
   - Una implementación de Higgsfield sin `model` real es un ejemplo y no se ofrece.
6. **Despliegue**:
   - overlays `cloud`, `onprem` y `hybrid`;
   - componentes de identidad por cloud, Temporal Cloud/TLS, ComfyUI remoto y Bedrock/Vertex;
   - `ClusterSecretStore` por gestor de secretos;
   - lakeFS sobre el almacenamiento de cada entorno;
   - workers externos siempre salientes, con TLS.
7. **Claude**: `STUDIO_LLM_PROVIDER` traduce a las variables del Agent SDK (`CLAUDE_CODE_USE_BEDROCK`,
   `CLAUDE_CODE_USE_VERTEX`…).

## Alternativas descartadas
- **Usar el plan web de Higgsfield desde la plataforma.** No tiene API: la API es un producto aparte con
  saldo propio. Lo hecho en la web se ingiere en bronze.
- **Desbordar a Higgsfield de forma automática.** Mezcla modelos y estéticas sin que nadie lo decida, y
  factura sin elección explícita.
- **Un ComfyUI único en la nube llamado desde el cluster sin worker.** Se pierde el patrón *pull* y la
  contrapresión de las colas.

## Consecuencias
- Nueva cola `gen-cloud` (worker sin GPU en el cluster) y, opcionalmente, `comfy-remote`.
- Los jobs de capacidad cambian de forma en el historial: hay que dejar terminar los jobs en curso antes
  de desplegar.
- Coste de Higgsfield acotado por plantilla (`est_usd` y tope por job) y por concurrencia. **No hay
  todavía tope por campaña.**
- Los overlays de Kubernetes no se han renderizado con `kustomize` en este cambio: revisa
  `kubectl kustomize infra/k8s/overlays/<modo>` antes del primer despliegue.
