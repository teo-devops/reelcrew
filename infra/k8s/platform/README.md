# Plataforma base (GitOps con Argo CD)

Instala en este orden (las `sync-wave` lo garantizan): operadores → datos → orquestación → studio.

| Wave | Componente              | Para qué                                          |
|------|-------------------------|---------------------------------------------------|
| 0    | External Secrets        | secretos desde tu vault                           |
| 0    | NVIDIA GPU Operator     | GPUs para ComfyUI / whisper                       |
| 0    | KEDA                    | autoescalado de workers por backlog de Temporal   |
| 0    | CloudNativePG           | Postgres HA (Temporal, lakeFS, catálogo pgvector) |
| 1    | Postgres cluster        | `studio-pg` (3 instancias)                        |
| 2    | Temporal                | orquestación durable                              |
| 2    | lakeFS                  | versionado git-like del lago de media             |
| 2    | Langfuse                | trazas de agentes (OpenTelemetry)                 |
| 3    | studio (kustomize)      | API, workers, ComfyUI                             |

Object storage: usa S3/GCS/Azure gestionado o Ceph RGW con Rook si es on-prem.
**Fija las versiones** (`targetRevision`) antes de ir a producción; los valores `<PIN>` son marcadores.

**Kitsu** (revisión de media) no tiene chart oficial: despliégalo como servicio aparte (VM o Kitsu
cloud) y apunta `STUDIO_KITSU_URL` a su dirección interna. El puente `kitsu-bridge` sí corre aquí.

**Search attributes de Temporal** (filtros por campaña, vídeo, plataforma y etapa), una vez por cluster:

```bash
for a in CampaignId VideoId Platform Stage; do
  temporal operator search-attribute create --namespace studio --name $a --type Keyword
done
```
Si no los registras, pon `STUDIO_TEMPORAL_SEARCH_ATTRIBUTES=false` o los workflows fallarán al arrancar.
