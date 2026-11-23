# ADR-0002 · Ubicación de la GPU y desacople de las herramientas de edición

**Estado:** aceptado · **Fecha:** 2026-11-19 · **Sustituye:** la parte de ComfyUI de ADR-0001

## Contexto
La primera versión ponía ComfyUI en pods GPU del cluster y los agentes lo llamaban por HTTP a través
de un MCP que esperaba hasta una hora dentro de una sola llamada. Preguntas abiertas:
¿Kubernetes resta rendimiento a la GPU? ¿Cómo desacoplamos la plataforma de Resolve/ComfyUI si al
final todo se controla por MCP?

## Análisis

### Rendimiento GPU: contenedor vs nativo
Un contenedor no virtualiza la GPU: el pod recibe el dispositivo y CUDA corre sobre el driver del host.
La velocidad de generación es prácticamente la misma. Lo que SÍ penaliza en el cluster es cómo se
despliega:
- modelos en volumen de red (cargar 20-30 GB tarda minutos vs segundos en NVMe local);
- arranques en frío / scale-to-zero (se pierden los modelos de VRAM);
- mezclar familias de modelos en la misma instancia (recarga constante de pesos);
- 1 GPU por pod sin MIG; time-slicing no aísla la VRAM.

### El riesgo real del "local": contención de VRAM
Resolve (4K, NR, Fusion) y un modelo de vídeo compiten por la misma VRAM. Un agente que lanza jobs a la
GPU de la workstation donde trabaja un colorista degrada o tumba ambas cosas.

### Debilidades del diseño anterior
1. No durable: si se corta la llamada MCP o reinicia el pod, el job se pierde.
2. Push sin backpressure: el cluster empuja trabajo esté libre la GPU o no.
3. Doble transferencia de resultados (GPU → pod → S3).

### MCP desacopla el transporte, no el vocabulario
Si roles y skills hablan las tools nativas de Resolve, la plataforma queda casada con Resolve aunque
todo pase por MCP.

## Decisión

1. **Separar decidir de ejecutar.** El bucle del agente corre donde convenga; la ejecución pesada es un
   **job durable** (`CapabilityJobWorkflow`) que atiende un **worker edge junto a la herramienta** (pull).
2. **Capas de capacidades** (`config/capabilities.yaml`): `gen.image`, `gen.video`, `timeline.preview`,
   `timeline.conform`, `render.master` → proveedor → activity (adaptador) + cola (máquina).
3. **ComfyUI por defecto en máquinas GPU dedicadas** (`infra/gpu-box`), nativo o Docker, modelos en NVMe,
   1 ComfyUI + 1 worker por GPU, **una cola por familia** (`comfy-video`, `comfy-image`) para mantener
   modelos calientes. Kubernetes queda como **componente opcional** (`infra/k8s/components/comfyui-gpu`)
   con las mismas optimizaciones (NVMe hostPath, siempre caliente, worker como sidecar, sin Service).
4. **OTIO como contrato del montaje.** `story-editor` entrega `.otio` + preview ffmpeg (sin NLE, en el
   cluster). `finishing-editor` lo conforma en la NLE. La NLE es un adaptador sustituible.
5. **Dos niveles de herramientas.** Operaciones de pipeline = capacidades deterministas (conform/render
   por la API de scripting, sin LLM). El MCP nativo de Resolve queda como vía de escape creativa, solo
   para roles de acabado que corren en la workstation.
6. **Skills en dos capas.** Oficio (neutral) y `tool-*` (específico). Un test impide que roles o skills
   de oficio nombren aplicaciones.

## Guía de ubicación

| Escenario | ComfyUI |
|---|---|
| 1-3 GPUs, equipo pequeño | GPU box dedicada (por defecto) |
| Workstation de edición con 1 GPU | solo uso interactivo del artista; **sin worker** |
| Workstation con 2 GPUs | GPU0 Resolve · GPU1 ComfyUI + worker |
| Muchas GPUs / multi-equipo | componente k8s `comfyui-gpu` |
| Picos | proveedor cloud adicional en `capabilities.yaml` |

## Consecuencias
- Cambiar de NLE o de motor generativo = nuevo proveedor + adaptador; agentes y workflows intactos.
- Si no hay worker para una cola, los jobs esperan (hasta 24 h) en lugar de fallar o saturar.
- El montaje es un dato versionado en lakeFS: comparable, revertible y previsualizable sin NLE.
- Coste: un rol más (finishing-editor) y la disciplina de mantener el OTIO como fuente de verdad del corte.
