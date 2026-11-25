# shellcheck shell=bash
# Construir y cargar imágenes en kind SOLO cuando cambia lo que entra en ellas (lo usa scripts/kind-up.sh).
#   content_hash <rutas…>                         12 hex del contenido (versionado + sin versionar, sin ignorados)
#   ensure_image <nombre> <hash> <contexto> [args]  construye <nombre>:<hash> si no existe y lo etiqueta :kind
#   ensure_loaded <nodo> <cluster> <nombre> <hash>  carga <nombre>:<hash> y :kind si el nodo no la tiene
# Depende de una función `build <tag> <contexto> [args…]` definida por quien lo incluye.

content_hash() {
  git ls-files -co --exclude-standard -z -- "$@" | sort -z \
    | xargs -0 sha256sum 2>/dev/null | sha256sum | cut -c1-12
}

ensure_image() {
  local name=$1 hash=$2 ctx=$3
  shift 3
  if [[ "${FORCE_BUILD:-}" != "1" ]] && docker image inspect "$name:$hash" >/dev/null 2>&1; then
    echo "  $name:$hash ya construida"
  else
    echo "  construyendo $name:$hash"
    build "$name:$hash" "$ctx" "$@"
  fi
  docker tag "$name:$hash" "$name:kind"
}

ensure_loaded() {
  local node=$1 cluster=$2 name=$3 hash=$4
  if docker exec "$node" crictl inspecti "docker.io/library/$name:$hash" >/dev/null 2>&1; then
    echo "  $name:$hash ya está en kind"
  else
    echo "  cargando $name:$hash en kind"
    kind load docker-image "$name:$hash" "$name:kind" --name "$cluster"
  fi
}
