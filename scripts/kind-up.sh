#!/usr/bin/env bash
# Levanta studio-agents entero en un clúster kind propio (`studio`) y lo verifica con studio-doctor.
#   scripts/kind-up.sh            crea (o reutiliza) el clúster, construye, carga, aplica y verifica; con una
#                                 GPU NVIDIA, además descarga los pesos y arranca ComfyUI + sus workers
#   Solo se construye, carga y reinicia lo que cambió (hash del contenido de cada imagen).
#   FORCE_BUILD=1                 reconstruye aunque no haya cambios
#   SKIP_BUILD=1                  no construye: usa las imágenes :kind que ya haya
#   STUDIO_GPU=off                no arranca la GPU local (también en .env)
#   STUDIO_GPU_MODELS=image,video,voice  familias de pesos a descargar · MODELS_DIR=… dónde (también en .env)
#   KIND_DNS="10.0.0.53 10.0.0.54" scripts/kind-up.sh
#       redes que bloquean el DNS que Docker da a los contenedores (p.ej. un daemon.json con 1.1.1.1 en una
#       red corporativa): usa esos servidores SOLO en lo que crea este script (builder de imágenes y nodo
#       kind). No toca la configuración de Docker ni del host.
# Requisitos: docker, kind, kubectl, uv y un .env (cp .env.example .env) con la credencial de Claude
# (ANTHROPIC_API_KEY; o STUDIO_LLM_PROVIDER=subscription con STUDIO_CLAUDE_OAUTH_TOKEN de `claude setup-token`;
# o STUDIO_LLM_PROVIDER=litellm con STUDIO_LITELLM_BASE_URL y STUDIO_LITELLM_API_KEY).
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
[[ -f .env ]] || { echo "Falta .env (cp .env.example .env y pon ANTHROPIC_API_KEY, STUDIO_CLAUDE_OAUTH_TOKEN o las variables de LiteLLM)" >&2; exit 1; }
envval() { { grep -E "^$1=" .env || true; } | tail -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//'; }
# shellcheck source=scripts/lib/build-cache.sh
source scripts/lib/build-cache.sh
NODE="${CLUSTER}-control-plane"
DATA_DIR="${STUDIO_DATA_DIR:-$(envval STUDIO_DATA_DIR)}"; DATA_DIR="${DATA_DIR:-$HOME/.local/share/studio-agents/kind-data}"

say "CA de confianza (redes con inspección TLS: WARP / proxy corporativo)"
# Bundle = CA públicas (certifi) + la CA corporativa, si hay. Va al ConfigMap studio-ca que montan la API y
# los workers (SSL_CERT_FILE para Python, NODE_EXTRA_CA_CERTS para el CLI de Claude que lanza el Agent SDK).
EXTRA_CA="${STUDIO_EXTRA_CA_FILE:-$(envval STUDIO_EXTRA_CA_FILE)}"
WARP_CA=/var/lib/cloudflare-warp/installed_cert.pem
[[ -z "$EXTRA_CA" && -r "$WARP_CA" ]] && EXTRA_CA="$WARP_CA"
CA_BUNDLE="${TMPDIR:-/tmp}/studio-ca.$$.pem"
trap 'rm -f "$CA_BUNDLE"' EXIT
cat "$(uv run python -c 'import certifi; print(certifi.where())')" > "$CA_BUNDLE"
if [[ -n "$EXTRA_CA" ]]; then
  [[ -r "$EXTRA_CA" ]] || { echo "STUDIO_EXTRA_CA_FILE=$EXTRA_CA no se puede leer" >&2; exit 1; }
  { echo; cat "$EXTRA_CA"; } >> "$CA_BUNDLE"
  echo "  añadida: $EXTRA_CA ($(openssl x509 -in "$EXTRA_CA" -noout -subject 2>/dev/null | sed 's/.*CN *= *//'))"
else
  echo "  solo CA públicas (sin STUDIO_EXTRA_CA_FILE ni WARP)"
fi
CA_HASH=$(sha256sum "$CA_BUNDLE" | cut -c1-12)

say "Credencial de Claude (antes de construir nada)"
LLM_PROBLEM=""
llm_rc=0
llm_out=$(SSL_CERT_FILE="$CA_BUNDLE" ANTHROPIC_API_KEY="$(envval ANTHROPIC_API_KEY)" \
  uv run studio-doctor --source local --area llm 2>&1) || llm_rc=$?
if [[ $llm_rc != 0 ]]; then
  LLM_PROBLEM=$(grep -vE "^\s*$" <<<"$llm_out" | tail -4)
  printf '\033[1;33m%s\033[0m\n%s\n' "AVISO: con la credencial de .env los agentes no podrán trabajar." "$LLM_PROBLEM"
  echo "Sigo: la plataforma, la GPU y el Playground funcionan sin Claude. Corrige .env y vuelve a ejecutar."
else
  echo "  correcta"
fi

if ! kind get clusters | grep -qx "$CLUSTER"; then
  busy=$(ss -ltnH 2>/dev/null | awk '{print $4}' | grep -oE ':(3001|8080|7233|8233|8000|8333|5432)$' | tr '\n' ' ' || true)
  [[ -z "$busy" ]] || { echo "Puertos ocupados en el host:$busy (¿compose levantado? make down)" >&2; exit 1; }
  say "Creando clúster kind '$CLUSTER'"
  mkdir -p "$DATA_DIR"
  sed "s#__STUDIO_DATA_DIR__#$DATA_DIR#" "$OVERLAY/cluster.yaml" > "${TMPDIR:-/tmp}/studio-kind.$$.yaml"
  kind create cluster --config "${TMPDIR:-/tmp}/studio-kind.$$.yaml" --wait 120s
  rm -f "${TMPDIR:-/tmp}/studio-kind.$$.yaml"
fi
# El nodo kind descarga imágenes por su cuenta (containerd): con inspección TLS (WARP) también tiene que confiar en
# la CA corporativa, o un clúster nuevo se queda en ImagePullBackOff. Idempotente: solo reinicia si cambia.
if [[ -n "$EXTRA_CA" ]] && ! docker exec -i "$NODE" cmp -s /usr/local/share/ca-certificates/studio-extra.crt - < "$EXTRA_CA" 2>/dev/null; then
  echo "  CA corporativa → nodo $NODE (containerd)"
  docker cp "$EXTRA_CA" "$NODE:/usr/local/share/ca-certificates/studio-extra.crt"
  docker exec "$NODE" sh -c 'update-ca-certificates >/dev/null && systemctl restart containerd'
  docker exec "$NODE" sh -c 'until crictl info >/dev/null 2>&1; do sleep 1; done'
fi
# ¿Dónde vive el material? En el host si el nodo monta DATA_DIR (clústeres creados con esta versión);
# si no, dentro del contenedor del nodo kind: sobrevive a borrar pods, pero no a kind-down.
if docker inspect "$NODE" --format '{{range .Mounts}}{{.Destination}} {{end}}' 2>/dev/null | grep -q /var/studio-data; then
  STORAGE_WHERE="$DATA_DIR (host)"
else
  STORAGE_WHERE="nodo kind $NODE:/var/studio-data (se pierde con kind-down; recrea el clúster para llevarlo al host)"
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
  # CA de confianza (certifi + WARP/corporativa) como secreto de build: git, pip, uv y npm la usan en los RUN
  set -- --secret "id=ca,src=$CA_BUNDLE" "$@"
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
# Lo que entra en cada imagen: si no cambia, ni se construye, ni se carga, ni se reinicia
AGENTS_HASH=$(content_hash pyproject.toml uv.lock README.md src .claude config workflows CLAUDE.md infra/docker/Dockerfile)
WEB_HASH=$(content_hash web)
if [[ "${SKIP_BUILD:-}" == "1" ]]; then
  docker tag studio-agents:kind "studio-agents:$AGENTS_HASH"
  docker tag studio-web:kind "studio-web:$WEB_HASH"
else
  say "Imágenes (solo se construye lo que cambió)"
  ensure_image studio-agents "$AGENTS_HASH" . -f infra/docker/Dockerfile --target base
  ensure_image studio-web "$WEB_HASH" web
fi
say "Imágenes en kind"
ensure_loaded "$NODE" "$CLUSTER" studio-agents "$AGENTS_HASH"
ensure_loaded "$NODE" "$CLUSTER" studio-web "$WEB_HASH"

say "Secreto studio-secrets (desde .env; no se imprime)"
kubectl --context "$CTX" get ns "$NS" >/dev/null 2>&1 || kubectl --context "$CTX" create ns "$NS"
LAKEFS_AK=$(envval STUDIO_LAKEFS_ACCESS_KEY); LAKEFS_AK=${LAKEFS_AK:-AKIAIOSFOLQUICKSTART}
LAKEFS_SK=$(envval STUDIO_LAKEFS_SECRET_KEY); LAKEFS_SK=${LAKEFS_SK:-wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY}
# Proveedor de Claude y sus credenciales, si .env los fija (el secreto manda sobre el ConfigMap):
# anthropic (ANTHROPIC_API_KEY), subscription (STUDIO_CLAUDE_OAUTH_TOKEN) o litellm (STUDIO_LITELLM_BASE_URL + STUDIO_LITELLM_API_KEY).
LLM_OPTS=()
for v in STUDIO_LLM_PROVIDER STUDIO_CLAUDE_OAUTH_TOKEN STUDIO_LITELLM_BASE_URL STUDIO_LITELLM_API_KEY STUDIO_DEFAULT_MODEL STUDIO_PLANNING_MODEL; do
  val=$(envval "$v"); [[ -n "$val" ]] && LLM_OPTS+=(--from-literal="$v=$val")
done
k create secret generic studio-secrets \
  --from-literal=ANTHROPIC_API_KEY="$(envval ANTHROPIC_API_KEY)" \
  "${LLM_OPTS[@]}" \
  --from-literal=STUDIO_LAKEFS_ACCESS_KEY="$LAKEFS_AK" \
  --from-literal=STUDIO_LAKEFS_SECRET_KEY="$LAKEFS_SK" \
  --from-literal=STUDIO_DATABASE_URL="postgresql://studio:studio@postgres:5432/studio" \
  --from-literal=STUDIO_STORAGE_PERSISTENT=true --from-literal=STUDIO_STORAGE_DATA_DIR="$STORAGE_WHERE" \
  --dry-run=client -o yaml > "${TMPDIR:-/tmp}/studio-secrets.$$.yaml"
# Los pods leen el secreto y la CA al arrancar: si cambian (clave, proveedor de Claude, CA…) hay que reiniciarlos
SECRETS_HASH=$({ grep -A100 '^data:' "${TMPDIR:-/tmp}/studio-secrets.$$.yaml"; echo "ca=$CA_HASH"; } \
  | sha256sum | cut -c1-12)
kubectl --context "$CTX" apply -f "${TMPDIR:-/tmp}/studio-secrets.$$.yaml" >/dev/null
rm -f "${TMPDIR:-/tmp}/studio-secrets.$$.yaml"
k create configmap studio-ca --from-file=ca-bundle.pem="$CA_BUNDLE" --dry-run=client -o yaml \
  | kubectl --context "$CTX" -n "$NS" apply -f - >/dev/null

# Imágenes del despliegue anterior (vacío en un clúster nuevo): deciden qué se reinicia
prev_agents=$(k get cm studio-build -o jsonpath='{.data.agents}' 2>/dev/null || true)
prev_web=$(k get cm studio-build -o jsonpath='{.data.web}' 2>/dev/null || true)
prev_secrets=$(k get cm studio-build -o jsonpath='{.data.secrets}' 2>/dev/null || true)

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
# Se reinicia solo lo que usa una imagen nueva. En un clúster nuevo es todo (los workers arrancaron antes
# que Temporal y así conectan sin esperar al backoff). Sin cambios no se toca nada.
deploys_with() {
  k get deploy -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.template.spec.containers[*].image}{"\n"}{end}' \
    | awk -v img="$1:kind" 'index($0, img) {print "deploy/" $1}'
}
restart=()
if [[ "$prev_agents" != "$AGENTS_HASH" || "$prev_secrets" != "$SECRETS_HASH" ]]; then
  [[ "$prev_secrets" != "$SECRETS_HASH" && -n "$prev_secrets" ]] && echo "  el secreto o la CA cambiaron (credenciales, proveedor de Claude o red)"
  mapfile -t -O "${#restart[@]}" restart < <(deploys_with studio-agents)
fi
[[ "$prev_web" != "$WEB_HASH" ]] && mapfile -t -O "${#restart[@]}" restart < <(deploys_with studio-web)
if ((${#restart[@]})); then
  echo "  reinicio: ${restart[*]}"
  k rollout restart "${restart[@]}" >/dev/null
else
  echo "  sin cambios de imagen: no se reinicia nada"
fi
k create configmap studio-build --from-literal=agents="$AGENTS_HASH" --from-literal=web="$WEB_HASH" \
  --from-literal=secrets="$SECRETS_HASH" \
  --dry-run=client -o yaml | kubectl --context "$CTX" -n "$NS" apply -f - >/dev/null
for d in studio-api studio-web worker-agents worker-media worker-gen-cloud; do k rollout status "deploy/$d" --timeout=300s; done
k get pods -o wide

# ------------------------------------------------------------------ GPU local (ComfyUI + workers)
GPU_MODE=${STUDIO_GPU:-$(envval STUDIO_GPU)}
GPU_STATE="desactivada (STUDIO_GPU=off)"
if [[ "${GPU_MODE:-auto}" != "off" ]]; then
  if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1 \
     && docker info --format '{{json .Runtimes}} {{json .CDISpecDirs}}' 2>/dev/null | grep -qi nvidia; then
    say "GPU local: pesos de los modelos (la primera vez, ~18 GB)"
    MODELS_DIR=${MODELS_DIR:-$(envval MODELS_DIR)}
    MODELS_DIR=${MODELS_DIR:-$HOME/.cache/studio/comfy-models}
    GPU_MODELS=${STUDIO_GPU_MODELS:-$(envval STUDIO_GPU_MODELS)}
    MODELS_DIR="$MODELS_DIR" STUDIO_GPU_MODELS="${GPU_MODELS:-image,video,voice}" \
      uv run --with huggingface_hub python scripts/models.py
    say "GPU local: imagen de ComfyUI (solo si cambió)"
    COMFY_HASH=$(content_hash infra/docker/comfyui.Dockerfile)
    ensure_image studio-comfyui "$COMFY_HASH" infra/docker -f infra/docker/comfyui.Dockerfile
    vram=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)
    comfy_args=--normalvram
    ((vram <= 12288)) && comfy_args=--lowvram
    say "GPU local: ComfyUI + workers de imagen, vídeo y voz (${vram} MiB de VRAM, $comfy_args)"
    MODELS_DIR="$MODELS_DIR" COMFYUI_ARGS="$comfy_args" COMFYUI_IMAGE="studio-comfyui:$COMFY_HASH" \
      STUDIO_AGENTS_IMAGE="studio-agents:$AGENTS_HASH" \
      docker compose -p studio-gpu -f infra/gpu-box/docker-compose.local.yml up -d --wait --wait-timeout 900
    # Espera a que Temporal vea a los tres workers (se registran unos segundos después de arrancar)
    for _ in $(seq 1 30); do
      live=$(curl -sf "http://localhost:8080/ops/health?area=workers" | python3 -c '
import json, sys
c = {x["id"]: x for x in json.load(sys.stdin)["checks"]}
print(sum(c.get(f"workers.comfy-{q}", {}).get("detail", {}).get("live_workers", 0) > 0 for q in ("image", "video", "voice")))
' 2>/dev/null || echo 0)
      [[ "$live" == 3 ]] && break
      sleep 3
    done
    GPU_STATE="ComfyUI en http://127.0.0.1:8188 · workers comfy-image, comfy-video y comfy-voice"
  else
    GPU_STATE="no hay una GPU NVIDIA que Docker pueda usar: imagen, vídeo y voz solo con proveedores en la nube"
    echo "  $GPU_STATE"
  fi
fi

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
  Empezar      http://localhost:3001/start   (qué está listo y qué falta)
  Servicios    http://localhost:3001/services   (todos los enlaces y dónde está el material)
  Material     $STORAGE_WHERE
  Diagnóstico  uv run studio-doctor   ·   web: Sistema → Salud
  GPU          $GPU_STATE
  Borrar       scripts/kind-down.sh   (conserva los pesos de los modelos y el material del host)
EOF
if [[ -n "$LLM_PROBLEM" ]]; then
  printf '\n\033[1;33m%s\033[0m\n%s\n' "OJO: la plataforma está arriba, pero los agentes no pueden trabajar (credencial de Claude):" "$LLM_PROBLEM"
  echo "Pon una ANTHROPIC_API_KEY válida, STUDIO_CLAUDE_OAUTH_TOKEN o las variables de LiteLLM en .env y vuelve a ejecutar make kind-up."
fi
