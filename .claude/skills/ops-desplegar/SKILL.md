---
name: ops-desplegar
description: Desplegar studio-agents en la infraestructura de quien lo descarga - elegir modo (compose local, kind, cloud, servidores propios o híbrido), preparar secretos, identidad, GPU y LLM, aplicar y verificar con el diagnóstico. Úsala para "instálalo", "despliégalo en mi clúster", "levántalo en kind", "pásalo a producción" o al cambiar de modo. Para diagnosticar una instalación que ya existe usa ops-operar.
---
# Desplegar studio-agents

Guías completas: `docs/SETUP.md` (local), `docs/DEPLOYMENT.md` (cloud / on-prem / híbrido),
`infra/k8s/platform/README.md` (operadores y servicios base con Argo CD). Esta skill es el camino y
los puntos de control; los detalles están ahí.

Herramientas: MCP **`studio-ops`** para ver (`doctor`, `k8s_overlays`, `k8s_render`, `k8s_pods`,
`k8s_events`, `k8s_logs`) y la terminal para hacer. **Cada paso que crea o cambia algo en la
infraestructura de la persona** (`docker compose up`, `kind create`, `kubectl apply`, secretos,
registros) se le **propone con el comando exacto y se ejecuta solo con su sí**.

## 1. Elegir modo (pregunta lo que no sepas; no supongas)
| Situación | Modo | Base |
|---|---|---|
| Probar en un portátil o servidor de desarrollo | **compose** | `make up` + `make init` |
| Probar los manifiestos de Kubernetes en local | **kind** | `make kind-up` (overlay `kind`: servicios base dentro, imágenes locales) |
| Clúster gestionado (EKS, GKE, AKS) | **cloud** | overlay `cloud` + componente `identity-*` |
| Servidores propios con GPU | **onprem** | overlay `onprem` (+ `comfyui-gpu`) |
| Clúster en la nube y GPUs/NLE en el estudio | **hybrid** | overlay `hybrid` (+ `temporal-cloud`) |

Datos que necesitas de la persona: dónde corre el LLM (API de Anthropic, Bedrock o Vertex), si hay
GPU propia (y dónde), si habrá workstation con la NLE, si Kitsu, qué almacenamiento S3 y qué registro
de imágenes. Con eso eliges overlay y componentes (`k8s_overlays` los lista con sus imágenes).

## 2. Requisitos y puntos de control
1. **Herramientas**: `docker`, `uv`; para k8s `kubectl` (y `kind` o acceso al clúster). Comprueba con
   `k8s_overlays` → `kubectl.context` y `cluster_reachable`. Confirma con la persona el contexto antes
   de tocar nada: un contexto equivocado despliega en el clúster de otro.
2. **Servicios base** (k8s): Temporal, Postgres, lakeFS, S3, Langfuse, KEDA, External Secrets, en el
   orden de `infra/k8s/platform/README.md` (sync-waves de Argo CD). En kind ya van dentro del overlay
   `kind` (`deps.yaml`: Temporal de desarrollo, Postgres, SeaweedFS y lakeFS, datos en emptyDir).
3. **Secretos**: `studio-secrets` (claves de lakeFS/S3, Postgres, LLM, Langfuse, Kitsu) vía
   ExternalSecret desde el vault de la persona, nunca en el repo ni en el chat. En kind lo crea
   `scripts/kind-up.sh` desde `.env` sin imprimirlo.
4. **Search attributes** de Temporal (una vez por clúster) o `STUDIO_TEMPORAL_SEARCH_ATTRIBUTES=false`.
5. **Render antes de aplicar**: `k8s_render <overlay>` y repasa con la persona qué se creará.
6. **Aplicar** (la persona): `kubectl apply -k infra/k8s/overlays/<overlay>`.
7. **Verificar**: `k8s_pods` hasta que todo esté `Running` y listo; si no, `k8s_events` y
   `k8s_logs` (skill `ops-operar`). Después **`doctor`**: el despliegue está hecho cuando no hay
   ningún `fail` en `temporal`, `storage`, `database` ni en las colas imprescindibles de `workers`.
8. **Prueba de humo**: `make demo` (o `POST /campaigns` con `examples/brief.json`) y comprueba que
   llega a `Plan creativo` en la web (/campaigns) y que aparece su gate en /approvals.

## kind en un paso
`make kind-up` (= `scripts/kind-up.sh`) hace los pasos 1–7 con contexto fijo `kind-studio`: crea el
clúster `studio` (puertos de compose en 127.0.0.1), construye y carga `studio-agents:kind` y
`studio-web:kind`, crea el secreto, aplica el overlay, inicializa el lago y ejecuta `studio-doctor`.
Comprueba antes que los puertos 3001/8080/7233/8233/8000/8333/5432 están libres (compose parado).
Sin GPU, `workers.comfy-*` sale en `fail`: es lo esperado hasta conectar una con `infra/gpu-box`
apuntando a `localhost:7233`. `make kind-down` lo borra todo (pide el sí antes).

## 3. GPU y edge
- GPU en el clúster: componente `comfyui-gpu` (NVIDIA GPU Operator instalado).
- GPU fuera: `infra/gpu-box` en cada máquina, con `STUDIO_TEMPORAL_ADDRESS` apuntando al frontend de
  Temporal (VPN o ingress gRPC con mTLS). La cola aparecerá en `doctor` → `workers.comfy-*`.
- Workstation de acabado: `make resolve-edge` (docs/SETUP.md §2). Es la cola `resolve-edge`.
- Proveedores de pago (Higgsfield, RunPod) solo si la persona los quiere y aporta sus claves: el
  despliegue nunca los activa por su cuenta (regla 9 de CLAUDE.md).

## 4. Al terminar, entrega
- Modo y overlay aplicados, contexto de kubectl, imágenes y etiquetas.
- Resultado de `doctor` (estado, avisos que quedan y por qué son aceptables).
- URLs (web, API `/docs`, Temporal UI, lakeFS, Langfuse) y qué falta (p.ej. sin GPU: generación por
  desborde o desactivada).

## Límites
- Nada de `kubectl delete`, `helm uninstall`, borrar volúmenes o namespaces sin un sí explícito que
  nombre exactamente qué se borra.
- No escribas secretos en ficheros del repo ni los repitas en el chat.
- No edites overlays de otra persona para "que funcione": propone un overlay o un parche nuevo.
