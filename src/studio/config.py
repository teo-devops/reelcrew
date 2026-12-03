"""Configuración centralizada (12-factor: todo por variables de entorno, prefijo STUDIO_)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STUDIO_", env_file=".env", extra="ignore")

    # --- Temporal (orquestación durable) ---
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "studio"
    # TLS / Temporal Cloud. Imprescindible en despliegue híbrido: los workers edge (GPU propia,
    # workstation) salen por internet hacia el Temporal del cloud.
    temporal_tls: bool = False
    temporal_tls_cert: str = ""                  # ruta al certificado de cliente (mTLS)
    temporal_tls_key: str = ""                   # ruta a la clave del cliente (mTLS)
    temporal_tls_ca: str = ""                    # CA propia del servidor (on-prem); vacío = CAs del sistema
    temporal_tls_server_name: str = ""
    temporal_api_key: str = ""                   # Temporal Cloud con API key (en lugar de mTLS)
    queue_agents: str = "studio-agents"          # agentes LLM genéricos (CPU)
    queue_media: str = "studio-media"            # ffmpeg / enriquecimiento (CPU/GPU)
    queue_resolve: str = "resolve-edge"          # workstations con DaVinci Resolve Studio
    queue_gfx_html: str = "gfx-html"             # overlays HTML (HyperFrames): Node 22 + Chromium

    # --- Almacenamiento medallón (S3 + lakeFS) ---
    s3_endpoint: str = "http://localhost:8333"
    s3_access_key: str = "studio"
    s3_secret_key: str = "studio-secret"
    lakefs_endpoint: str = "http://localhost:8000"
    # Endpoint con el que el NAVEGADOR llega a lakeFS (URLs firmadas para ver/escuchar). Vacío = lakefs_endpoint.
    # En un clúster el interno (http://lakefs:8000) no resuelve fuera: pon aquí el público (ingress o puerto).
    lakefs_public_endpoint: str = ""
    lakefs_access_key: str = "AKIAIOSFOLQUICKSTART"
    lakefs_secret_key: str = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    lakefs_repo: str = "media"
    lakefs_main_branch: str = "main"
    lakefs_bucket: str = "lakefs-media"          # bucket S3 donde lakeFS guarda los objetos (scripts/bootstrap.py)
    # ¿Sobrevive el material a borrar los pods? kind lo monta desde storage_data_dir del host (kind-up.sh).
    storage_persistent: bool = False
    storage_data_dir: str = ""

    # --- Catálogo ---
    database_url: str = "postgresql://studio:studio@localhost:5432/studio"

    # --- Integraciones creativas ---
    comfyui_url: str = "http://localhost:8188"
    comfyui_headers: str = ""                    # cabeceras extra "K: v; K2: v2" (ComfyUI detrás de proxy con auth)
    comfyui_remote_url: str = ""                 # ComfyUI en la nube (RunPod Pod, Modal, VM): activa comfy-remote

    # --- Generación en la nube (proveedores de pago: solo se usan si alguien los elige) ---
    # Indicadores NO secretos (ConfigMap): quién elige la ruta (API, agentes) no ve las claves, que solo
    # tiene el worker gen-cloud. Si no se fijan y las claves están en este proceso (compose), se activan.
    higgsfield_enabled: bool = False
    # Acabado en DaVinci Resolve (workstation con worker resolve-edge). Sin él, el acabado es ffmpeg en el
    # cluster (ADR-0009): conform desde originales, look de color, loudness y master.
    resolve_enabled: bool = False
    # Sesión interactiva en Resolve antes del QA (ADR-0010): una estación con Resolve Studio y su worker
    # `resolve-jobs` (make resolve-jobs). Sin ella, la marca del brief se ignora y se avisa en los riesgos.
    resolve_session_enabled: bool = False
    queue_resolve_jobs: str = "resolve-jobs"     # jobs deterministas de Resolve (1 a la vez); resolve-edge = agentes
    runpod_enabled: bool = False
    higgsfield_api_key_id: str = ""              # console.higgsfield.ai (la API es aparte del plan web)
    higgsfield_api_key_secret: str = ""
    higgsfield_base_url: str = "https://api.higgsfield.ai"
    higgsfield_concurrency: int = 4              # envíos simultáneos (ver límites de la cuenta en la consola)
    higgsfield_max_usd_per_job: float = 5.0      # tope por job según el coste estimado de la plantilla
    runpod_api_key: str = ""
    runpod_endpoint_image: str = ""              # id del endpoint serverless worker-comfyui para imagen
    runpod_endpoint_video: str = ""              # id del endpoint serverless worker-comfyui para vídeo
    runpod_endpoint_voice: str = ""              # id del endpoint serverless worker-comfyui para voz

    # Importar marcas desde internet (web → Marca): hosts permitidos separados por comas; vacío = cualquier
    # host público (nunca IPs privadas, loopback ni metadatos). Figma: token personal solo si se importa por API.
    brand_import_hosts: str = ""
    figma_token: str = ""
    runpod_base_url: str = "https://api.runpod.ai/v2"
    # --- Grafismo ---
    gfx_html_enabled: bool = False               # hay worker gfx-html (HyperFrames): ofrece ese proveedor
    # MCP oficial de Resolve Studio 21.1+ (File › Setup AI Assistants lo instala junto al binario).
    resolve_mcp_command: str = "/opt/resolve/bin/ResolveMCP"
    resolve_mcp_args: str = ""

    # --- Observabilidad (OpenTelemetry -> Langfuse u otro backend OTLP) ---
    otel_endpoint: str = ""                      # p.ej. http://langfuse-web:3000/api/public/otel ; vacío = off
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_url: str = "http://localhost:3000"  # URL pública para enlazar trazas desde la web
    langfuse_project_id: str = "studio"
    otel_log_content: bool = False               # prompts/salidas de tools en las trazas (solo si está aprobado)
    temporal_search_attributes: bool = True      # requiere registrarlos en el servidor (ver docs/SETUP.md)
    activity_feed: bool = True                   # publica la actividad de los agentes (NOTIFY) para la web

    # --- Interfaces ---
    # API cuya salud diagnostican studio-doctor y el MCP studio-ops (la del despliegue, no este proceso).
    # Vacío = comprobar solo desde este proceso.
    ops_api_url: str = "http://localhost:8080"
    temporal_ui_url: str = "http://localhost:8233"
    api_public_url: str = "http://localhost:8080"   # la API vista desde el navegador (su /docs)
    comfyui_ui_url: str = "http://localhost:8188"   # ComfyUI visto desde el navegador
    lakefs_ui_url: str = "http://localhost:8000"
    web_origins: str = "http://localhost:3001"   # CORS de la API, separadas por coma

    # --- Kitsu (revisión de media) ---
    kitsu_url: str = ""                          # API interna, p.ej. http://kitsu ; vacío = gates de media en la web
    kitsu_public_url: str = "http://localhost:8090"
    kitsu_user: str = ""
    kitsu_password: str = ""
    kitsu_poll_s: int = 30

    # --- Agentes ---
    # anthropic (API de Anthropic, ANTHROPIC_API_KEY) | subscription (suscripción Pro/Max de Claude, token de
    # `claude setup-token`) | bedrock (Amazon Bedrock) | vertex (Google Cloud Agent Platform) |
    # litellm (pasarela LiteLLM con API compatible con Anthropic). Cada uno con sus propias credenciales:
    # cambiar de proveedor no toca las de los demás. Ids de modelo por plataforma: docs/DEPLOYMENT.md.
    llm_provider: str = "anthropic"
    claude_oauth_token: str = ""                 # subscription: token de `claude setup-token` (secreto)
    litellm_base_url: str = ""                   # litellm: URL del proxy, p.ej. https://litellm.midominio.com
    litellm_api_key: str = ""                    # litellm: clave virtual del proxy (secreto)
    aws_region: str = ""                         # bedrock; vacío = la del perfil/rol de AWS
    vertex_project_id: str = ""                  # vertex
    vertex_region: str = "global"                # vertex: global, eu, us o una región
    default_model: str = "claude-sonnet-5-5"
    planning_model: str = "claude-opus-5-5"
    max_budget_usd_per_task: float = 3.0
    max_budget_usd_per_campaign: float = 60.0    # tope de la campaña si el brief no fija otro
    upload_max_mb: int = 4096                    # tope por vídeo subido desde la web (material a bronze)
    max_turns_per_task: int = 40

    repo_root: Path = REPO_ROOT

    @model_validator(mode="after")
    def _providers_from_keys(self) -> Settings:
        # Un solo proceso con las claves (compose, desarrollo): no hace falta el indicador aparte.
        if self.higgsfield_api_key_id and self.higgsfield_api_key_secret:
            self.higgsfield_enabled = True
        if self.runpod_api_key:
            self.runpod_enabled = True
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
