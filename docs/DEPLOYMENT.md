# Despliegue: cloud, servidores propios o híbrido

La misma plataforma corre en tres formas. Lo que cambia es **dónde vive cada pieza**, nunca el código:
agentes, skills y workflows piden *capacidades*, y la configuración decide quién las ejecuta y dónde.

| | **Cloud** (EKS / GKE / AKS) | **Servidores propios** (k3s / RKE2) | **Híbrido** |
|---|---|---|---|
| Orquestación (Temporal) | en el cluster o Temporal Cloud | en el cluster | Temporal Cloud o el del cluster con TLS |
| API, web, agentes | cluster | cluster | cluster en cloud |
| GPU para ComfyUI | nodos GPU del cluster y/o GPU en la nube | GPUs propias (en el cluster o `infra/gpu-box`) | **GPUs de la oficina** (`infra/gpu-box`) + desborde a la nube |
| NLE (Resolve) | workstation edge | workstation edge | workstation edge |
| Media (lakeFS) | S3 / GCS / Azure Blob | Ceph RGW / MinIO / SeaweedFS | S3 / GCS / Blob |
| Secretos | AWS SM / GCP SM / Key Vault | Vault / OpenBao | los del cloud |
| Claude | API de Anthropic, Bedrock o Vertex | API de Anthropic | cualquiera |
| Overlay | `infra/k8s/overlays/cloud` | `infra/k8s/overlays/onprem` | `infra/k8s/overlays/hybrid` |

Las máquinas fuera del cluster (GPUs, workstations) **solo hacen conexiones salientes** hacia Temporal y
lakeFS: no hay que abrir puertos en la oficina.

---

## 1. Cloud (Kubernetes gestionado)

1. **Plataforma** (`infra/k8s/platform`, con Argo CD): External Secrets, KEDA, CloudNativePG (o la base de
   datos gestionada del cloud: basta con `STUDIO_DATABASE_URL`), Temporal, lakeFS, Langfuse. Para nodos
   GPU, el NVIDIA GPU Operator.
2. **Secretos**: aplica el `ClusterSecretStore` de tu cloud (`platform/secret-stores/aws|gcp|azure.yaml`).
3. **Almacenamiento**: en `platform/values/lakefs.yaml` elige `s3`, `gs` o `azure`. La plataforma siempre
   habla con lakeFS por su pasarela S3, así que el cambio no toca el código.
4. **Identidad**: en `overlays/cloud/kustomization.yaml` deja UNO de `identity-aws` / `identity-gcp` /
   `identity-azure` y pon el rol o la cuenta de servicio. Los pods acceden a almacenamiento, secretos y
   Bedrock/Vertex sin claves.
5. **GPU**: elige una o varias opciones.
   - nodos GPU en el cluster → componente `comfyui-gpu`;
   - GPU en la nube con URL (RunPod Pod, Modal, VM) → componente `comfy-remote`;
   - GPU bajo demanda → RunPod Serverless (`STUDIO_RUNPOD_*`), sin componente;
   - Higgsfield (`STUDIO_HIGGSFIELD_*`), sin componente.
6. `kubectl apply -k infra/k8s/overlays/cloud`.
7. Search attributes de Temporal: una vez por cluster (comando en `infra/k8s/platform/README.md`).

## 2. Servidores propios con GPU

1. Kubernetes ligero en tus servidores (k3s o RKE2) + NVIDIA GPU Operator en los nodos con GPU.
2. Almacenamiento S3 propio: **Ceph RGW** (con Rook) o **MinIO**. En `lakefs.yaml`: `type: s3`,
   `endpoint`, `force_path_style: true`.
3. Secretos: Vault/OpenBao (`platform/secret-stores/vault.yaml`).
4. GPUs:
   - **dentro del cluster** con el componente `comfyui-gpu` (ya incluido en el overlay `onprem`): modelos
     en NVMe local del nodo, siempre calientes;
   - **o fuera**, una máquina por GPU con `infra/gpu-box` (Docker, rendimiento nativo). Si eliges esta
     opción, quita el componente del overlay.
5. Registro de imágenes propio (`registry.studio.internal` en el overlay) y DNS interno.
6. `kubectl apply -k infra/k8s/overlays/onprem`.

Un solo servidor sin Kubernetes también vale para empezar: `infra/compose` (todo) + `infra/gpu-box`
(GPUs). Para producción con varios usuarios, mejor k3s.

## 3. Híbrido (cluster en la nube + GPUs propias)

1. Despliega el cluster como en **1** con `overlays/hybrid`. Ya incluye el componente `temporal-cloud`,
   porque los workers de fuera necesitan llegar a Temporal por internet con TLS. Ese componente también
   apunta el autoescalado (KEDA) a Temporal Cloud con la misma API key.
   - **Temporal Cloud**: `STUDIO_TEMPORAL_ADDRESS`, `STUDIO_TEMPORAL_NAMESPACE`, `STUDIO_TEMPORAL_API_KEY`.
   - **Tu Temporal** expuesto con un ingress gRPC y mTLS: `STUDIO_TEMPORAL_TLS=true`,
     `STUDIO_TEMPORAL_TLS_CERT` / `_KEY` / `_CA`. Admiten una ruta o el PEM directamente.
2. Expón lakeFS por HTTPS (ingress) para que las GPUs suban sus resultados. Pon esa URL en
   `STUDIO_LAKEFS_PUBLIC_ENDPOINT`: con ella se firman las URLs con las que la web reproduce audio, vídeo
   e imágenes. El endpoint interno (`http://lakefs...svc`) no resuelve desde el navegador.
   Si pones un ingress delante de la web/API, sube su tope de cuerpo para la subida de material (vídeos de
   hasta `STUDIO_UPLOAD_MAX_MB`, 4 GB por defecto), p. ej. `nginx.ingress.kubernetes.io/proxy-body-size: 4g`.
3. En cada máquina GPU de la oficina: `infra/gpu-box` con esas variables (ver su README).
4. Desborde: si la GPU de la oficina está ocupada o apagada, los jobs pasan a la nube tras unos minutos.
   Configúralo con `overflow` en `config/capabilities.yaml` y `STUDIO_RUNPOD_*`.

---

## Proveedores de generación

| Proveedor | Qué es | Cuándo se usa | Configuración |
|---|---|---|---|
| `comfy-local` | ComfyUI en tu GPU (cluster o gpu-box) | **por defecto** | nada (worker edge en la GPU) |
| `comfy-remote` | ComfyUI en una GPU de la nube con URL (RunPod Pod, Modal, VM) | si se elige | `STUDIO_COMFYUI_REMOTE_URL` (+ `STUDIO_COMFYUI_HEADERS`) y el componente `comfy-remote` |
| `runpod-serverless` | ComfyUI en RunPod Serverless (`worker-comfyui`), por segundo de GPU | desborde automático, o si se elige | `STUDIO_RUNPOD_API_KEY`, `STUDIO_RUNPOD_ENDPOINT_IMAGE` / `_VIDEO` |
| `higgsfield` | API de Higgsfield (catálogo de modelos de imagen y vídeo) | **solo si se elige** | `STUDIO_HIGGSFIELD_API_KEY_ID` / `_SECRET` |

**Cómo se elige** (de más a menos prioridad):
1. el proveedor que pide el agente o la persona;
2. el de la campaña (`generation_providers` del brief, p. ej. `{"gen.video": "higgsfield"}`);
3. el del rol (`providers` en `config/routing.yaml`);
4. el de la plantilla;
5. el de por defecto.

Solo entra en la elección un proveedor configurado y que implemente la plantilla. Ningún proveedor de
pago es el defecto. La única excepción automática es el **desborde a RunPod**, y solo si lo has
configurado con sus claves: si no quieres gasto automático, no pongas `STUDIO_RUNPOD_*` o quita `overflow`.
La decisión queda en el historial del job, con su motivo (`route_reason`, y `overflow_from` si desbordó).

**Plantillas en varios proveedores.** `txt2img_basic` existe en `workflows/comfyui/` y en
`workflows/higgsfield/`. El agente pide `txt2img_basic` y el proveedor elegido usa su implementación. Las
plantillas de RunPod son las mismas de ComfyUI: mismo grafo en otra GPU.

**Higgsfield en concreto.** El plan web de higgsfield.ai y la API son productos distintos, con saldo
propio. La plataforma usa la API: claves en console.higgsfield.ai. Lo que el equipo genere a mano en la
web se trae ingiriéndolo en bronze, como cualquier otro material. Detalles en
`workflows/higgsfield/README.md` y en la skill `tool-higgsfield`.

**Coste.**
- Cada plantilla de Higgsfield declara `est_usd`, y un job por encima de
  `STUDIO_HIGGSFIELD_MAX_USD_PER_JOB` no se envía.
- `STUDIO_HIGGSFIELD_CONCURRENCY` es el número de generaciones de Higgsfield a la vez **por pod**
  `gen-cloud`, contando la espera del resultado. Con varias réplicas, el total es ese valor por las
  réplicas. Los límites reales de la cuenta están en la consola de Higgsfield; si se superan, Higgsfield
  encola y la plataforma espera.
- **No se paga dos veces.** La `Idempotency-Key` es estable por job: si un worker cae a mitad de una
  generación, el reintento retoma la misma petición. Solo se pide una nueva si Higgsfield devuelve
  `failed`, como mucho 3 veces por job. Una caída o un reinicio no cancelan en Higgsfield; solo cancela
  una cancelación pedida desde la plataforma.
- Las salidas se copian a silver en cuanto terminan, porque Higgsfield las borra a los 7 días.

---

## Acabado: sin NLE o con DaVinci Resolve (ADR-0009)
Por defecto el acabado (conform desde originales, color, mezcla, loudness y master) corre con ffmpeg en la
cola `studio-media` del cluster: no hace falta ninguna workstation. Si el estudio tiene una estación con
DaVinci Resolve Studio y quiere acabar ahí, pon `STUDIO_RESOLVE_ENABLED: "true"` en el ConfigMap y arranca
su worker (`make resolve-edge`); colorista, sonido y acabado pasan entonces a la cola `resolve-edge`.

## Claude: API de Anthropic, suscripción de Claude, Bedrock, Vertex o LiteLLM

| | `STUDIO_LLM_PROVIDER` | Credenciales | Ids de modelo (`STUDIO_DEFAULT_MODEL` / `_PLANNING_MODEL`) |
|---|---|---|---|
| API de Anthropic | `anthropic` | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5`, `claude-opus-5-5` |
| Suscripción de Claude (Pro/Max) | `subscription` | `STUDIO_CLAUDE_OAUTH_TOKEN` (de `claude setup-token`) | `claude-sonnet-5-5`, `claude-opus-5-5` |
| Amazon Bedrock | `bedrock` (+ `STUDIO_AWS_REGION`) | rol del pod (IRSA), perfil o `AWS_BEARER_TOKEN_BEDROCK` | perfiles de inferencia, p. ej. `eu.anthropic.claude-opus-5-5` |
| Google Cloud (Vertex) | `vertex` (+ `STUDIO_VERTEX_PROJECT_ID`, `STUDIO_VERTEX_REGION`) | Workload Identity / ADC | `claude-opus-5-5` |
| Pasarela LiteLLM | `litellm` (+ `STUDIO_LITELLM_BASE_URL`) | `STUDIO_LITELLM_API_KEY` (clave virtual) | los que exponga el proxy; mejor los oficiales |

- **Cada proveedor tiene sus propias credenciales**: cambiar `STUDIO_LLM_PROVIDER` no toca las de los demás,
  así que puedes tener la clave de Anthropic y la de LiteLLM a la vez y usar la que te convenga.
- **Suscripción**: `claude setup-token` (con tu sesión de Claude Code) da un token de un año. Los agentes gastan
  la cuota de la suscripción, la misma que tu Claude Code: una campaña con varios agentes puede agotar el límite
  de 5 horas. Es para uso personal; para un equipo o producción, clave de API o LiteLLM. Con este proveedor la
  `ANTHROPIC_API_KEY` no llega al agente (si llegara, Claude Code la usaría antes que el token). El tope de
  presupuesto por tarea sigue aplicándose sobre el coste estimado. Salud comprueba que el token se acepta, no
  cuánta cuota queda.
- **LiteLLM**: el agente habla con el proxy (`ANTHROPIC_BASE_URL` + la clave del proxy); tu
  `ANTHROPIC_API_KEY` nunca se envía al proxy. Salud comprueba la clave y que el proxy exponga los dos
  modelos configurados. El coste de cada tarea se estima por el nombre del modelo: con nombres oficiales
  (`claude-opus-5-5`) funciona el tope de presupuesto; con un alias propio, no (lo avisa Salud) y el gasto
  real lo ves en LiteLLM. En k8s, añade `STUDIO_LITELLM_API_KEY` al secreto y los otros dos valores al
  ConfigMap; en kind basta con ponerlos en `.env` y `make kind-up`.

- En k8s, los componentes `llm-bedrock` y `llm-vertex` ponen estos valores.
- Los workers comprueban la configuración al arrancar: avisan si un id no tiene el formato de la
  plataforma y no arrancan si falta el proyecto de Vertex.
- En Bedrock el agente no tiene la herramienta de búsqueda web.
- Comprueba en la consola de tu cloud que los modelos están habilitados en tu cuenta o proyecto y en tu
  región.

---

## Secretos de proveedores

Las claves de Higgsfield y RunPod van en secretos aparte y opcionales (`studio-higgsfield`,
`studio-runpod`), y solo las montan los pods que generan (`gen-cloud`). Para que la plataforma ofrezca un
proveedor, actívalo en el ConfigMap con `STUDIO_HIGGSFIELD_ENABLED: "true"` o `STUDIO_RUNPOD_ENABLED:
"true"` y los ids de endpoint de RunPod. Quien elige la ruta (API y agentes) mira esos indicadores, no
las claves. En compose y en desarrollo basta con poner las claves en `.env`: el indicador se activa solo. Con Bedrock o Vertex, los
componentes `llm-*` quitan además la API key de Anthropic del secreto principal.

## Antes de actualizar

Este cambio altera lo que emiten los workflows de jobs de capacidad (ruta fijada al empezar, desborde).
Deja terminar o cancela los jobs y campañas en curso antes de reiniciar los workers, o despliega con
Worker Versioning (ver ADR-0003 y ADR-0004).
