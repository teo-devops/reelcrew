#!/usr/bin/env bash
# Levanta studio-agents entero en un clúster kind propio (`studio`) y lo verifica con studio-doctor.
#   scripts/kind-up.sh            crea (o reutiliza) el clúster, construye, carga, aplica y verifica
#   SKIP_BUILD=1 scripts/kind-up.sh   reutiliza las imágenes studio-agents:kind / studio-web:kind
#   KIND_DNS="10.0.0.53 10.0.0.54" scripts/kind-up.sh
#       redes que bloquean el DNS que Docker da a los contenedores (p.ej. un daemon.json con 1.1.1.1 en una
#       red corporativa): usa esos servidores SOLO en lo que crea este script (builder de imágenes y nodo
#       kind). No toca la configuración de Docker ni del host.
# Requisitos: docker, kind, kubectl, uv y un .env (cp .env.example .env) con ANTHROPIC_API_KEY.
# Todo kubectl va con --context kind-studio: nunca toca otro clúster.
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER=studio
CTX="kind-${CLUSTER}"
NS=studio
OVERLAY=infra/k8s/overlays/kind
k() { kubectl --context "$CTX" -n "$NS" "$@"; }
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

for bin in docker kind kubectl uv; do command -v "$bin" >/dev/null || { echo "Falta $bin" >&2; exit 1; }; done
[[ -f .env ]] || { echo "Falta .env (cp .env.example .env y pon ANTHROPIC_API_KEY o las variables de LiteLLM)" >&2; exit 1; }
envval() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//'; }

if ! kind get clusters | grep -qx "$CLUSTER"; then
  busy=$(ss -ltnH 2>/dev/null | awk '{print $4}' | grep -oE ':(3001|8080|7233|8233|8000|8333|5432)$' | tr '\n' ' ' || true)
  [[ -z "$busy" ]] || { echo "Puertos ocupados en el host:$busy (¿compose levantado? make down)" >&2; exit 1; }
  say "Creando clúster kind '$CLUSTER'"
  kind create cluster --config "$OVERLAY/cluster.yaml" --wait 120s
fi

if [[ -n "${KIND_DNS:-}" ]]; then
  say "DNS del nodo kind: $KIND_DNS"
  node="${CLUSTER}-control-plane"
  # shellcheck disable=SC2086
  docker exec "$node" sh -c "printf 'nameserver %s\n' $KIND_DNS > /etc/resolv.conf"
  kubectl --context "$CTX" -n kube-system rollout restart deploy/coredns >/dev/null
fi

build() {   # build <tag> <contexto> [args…]: con KIND_DNS, en un builder buildx propio con esos DNS
  local tag=$1 ctx=$2; shift 2
  if [[ -n "${KIND_DNS:-}" ]]; then
    if ! docker buildx inspect studio-dns >/dev/null 2>&1; then
      cfg=$(mktemp); { echo "[dns]"; printf 'nameservers = [%s]\n' "$(printf '"%s",' $KIND_DNS | sed 's/,$//')"; } > "$cfg"
      docker buildx create --name studio-dns --driver docker-container --buildkitd-config "$cfg" >/dev/null
    fi
    # [dns] cubre los RUN; el propio buildkitd resuelve los registros con el resolv.conf de su contenedor
    docker buildx inspect --bootstrap studio-dns >/dev/null
    # shellcheck disable=SC2086
    docker exec buildx_buildkit_studio-dns0 sh -c "printf 'nameserver %s\n' $KIND_DNS > /etc/resolv.conf"
    docker buildx build --builder studio-dns --load --progress=quiet -t "$tag" "$@" "$ctx"
  else
    docker build -q -t "$tag" "$@" "$ctx"
  fi
}
if [[ "${SKIP_BUILD:-}" != "1" ]]; then
  say "Construyendo imágenes"
  build studio-agents:kind . -f infra/docker/Dockerfile --target base
  build studio-web:kind web
fi
say "Cargando imágenes en kind"
kind load docker-image studio-agents:kind studio-web:kind --name "$CLUSTER"

say "Secreto studio-secrets (desde .env; no se imprime)"
kubectl --context "$CTX" get ns "$NS" >/dev/null 2>&1 || kubectl --context "$CTX" create ns "$NS"
LAKEFS_AK=$(envval STUDIO_LAKEFS_ACCESS_KEY); LAKEFS_AK=${LAKEFS_AK:-AKIAIOSFOLQUICKSTART}
LAKEFS_SK=$(envval STUDIO_LAKEFS_SECRET_KEY); LAKEFS_SK=${LAKEFS_SK:-wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY}
# Proveedor de Claude y sus credenciales, si .env los fija (el secreto manda sobre el ConfigMap):
# anthropic (ANTHROPIC_API_KEY) o litellm (STUDIO_LITELLM_BASE_URL + STUDIO_LITELLM_API_KEY).
LLM_OPTS=()
for v in STUDIO_LLM_PROVIDER STUDIO_LITELLM_BASE_URL STUDIO_LITELLM_API_KEY STUDIO_DEFAULT_MODEL STUDIO_PLANNING_MODEL; do
  val=$(envval "$v"); [[ -n "$val" ]] && LLM_OPTS+=(--from-literal="$v=$val")
done
k create secret generic studio-secrets \
  --from-literal=ANTHROPIC_API_KEY="$(envval ANTHROPIC_API_KEY)" \
  "${LLM_OPTS[@]}" \
  --from-literal=STUDIO_LAKEFS_ACCESS_KEY="$LAKEFS_AK" \
  --from-literal=STUDIO_LAKEFS_SECRET_KEY="$LAKEFS_SK" \
  --from-literal=STUDIO_DATABASE_URL="postgresql://studio:studio@postgres:5432/studio" \
  --dry-run=client -o yaml | kubectl --context "$CTX" apply -f - >/dev/null

say "Aplicando $OVERLAY"
kubectl --context "$CTX" apply -k "$OVERLAY"

say "Esperando servicios base"
for d in postgres temporal s3 lakefs; do k rollout status "deploy/$d" --timeout=300s; done

say "Inicializando lago (bucket + repositorio lakeFS)"
# Reintentos: justo tras un cambio de pod, lakeFS puede tardar unos segundos en atender (migraciones)
for i in 1 2 3 4 5 6; do
  STUDIO_S3_ENDPOINT=http://localhost:8333 STUDIO_LAKEFS_ENDPOINT=http://localhost:8000 \
  STUDIO_LAKEFS_ACCESS_KEY="$LAKEFS_AK" STUDIO_LAKEFS_SECRET_KEY="$LAKEFS_SK" \
    uv run python scripts/bootstrap.py && break
  [[ $i == 6 ]] && { echo "No se pudo inicializar el lago" >&2; exit 1; }
  echo "lakeFS aún no responde; reintento en 10 s ($i/6)"; sleep 10
done

say "Esperando la plataforma"
# Los workers arrancaron antes que Temporal: se reinician para que conecten sin esperar al backoff
k rollout restart deploy/studio-api deploy/worker-agents deploy/worker-media deploy/worker-gen-cloud >/dev/null
for d in studio-api studio-web worker-agents worker-media worker-gen-cloud; do k rollout status "deploy/$d" --timeout=300s; done
k get pods -o wide

say "Diagnóstico del despliegue (studio-doctor vía la API del clúster)"
k rollout status deploy/studio-api --timeout=120s >/dev/null
# El pod anterior de la API puede seguir terminando unos segundos: se reintenta mientras no responda (código 2)
for i in 1 2 3 4 5 6; do
  rc=0; STUDIO_OPS_API_URL=http://localhost:8080 uv run studio-doctor --source api || rc=$?
  [[ $rc != 2 ]] && break
  sleep 5
done

cat <<EOF

Listo.
  Web          http://localhost:3001
  API          http://localhost:8080/docs
  Temporal UI  http://localhost:8233
  lakeFS       http://localhost:8000
  Diagnóstico  uv run studio-doctor   ·   web: Sistema → Salud
  Borrar       scripts/kind-down.sh
EOF
