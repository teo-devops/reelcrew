# Gestores de secretos (External Secrets Operator)

`base/externalsecret.yaml` lee de un `ClusterSecretStore` llamado `default`. Aplica UNO de estos según
dónde despliegues (y ajusta región / proyecto / vault):

| Fichero | Para |
|---|---|
| `aws.yaml` | AWS Secrets Manager (EKS, con IRSA) |
| `gcp.yaml` | Google Secret Manager (GKE, con Workload Identity) |
| `azure.yaml` | Azure Key Vault (AKS, con Workload ID) |
| `vault.yaml` | HashiCorp Vault / OpenBao (on-prem) |

Claves que espera studio: `studio/anthropic`, `studio/lakefs`, `studio/postgres`, `studio/langfuse`,
`studio/kitsu` y, opcionales, `studio/higgsfield`, `studio/runpod`, `studio/comfy-remote`,
`studio/temporal-cloud`.
