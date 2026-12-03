"""Dónde corre Claude para los agentes: API de Anthropic, suscripción de Claude, Amazon Bedrock, Google Cloud
(Vertex) o LiteLLM.

El Agent SDK lanza el CLI de Claude Code, que elige plataforma por variables de entorno:
  anthropic:    ANTHROPIC_API_KEY (clave de la Console, pago por uso)
  subscription: CLAUDE_CODE_OAUTH_TOKEN (de STUDIO_CLAUDE_OAUTH_TOKEN; se genera con `claude setup-token` y gasta
                la cuota de la suscripción Pro/Max). La ANTHROPIC_API_KEY se vacía para el agente: si llegara,
                Claude Code la usaría antes que el token y cobraría por API.
  bedrock: CLAUDE_CODE_USE_BEDROCK=1 (+ AWS_REGION; credenciales por la cadena estándar de AWS:
           rol de la instancia/pod (IRSA), perfil o AWS_BEARER_TOKEN_BEDROCK)
  vertex:  CLAUDE_CODE_USE_VERTEX=1 + CLOUD_ML_REGION + ANTHROPIC_VERTEX_PROJECT_ID
           (credenciales por Application Default Credentials / Workload Identity)
  litellm: ANTHROPIC_BASE_URL + ANTHROPIC_AUTH_TOKEN hacia el proxy (de STUDIO_LITELLM_BASE_URL y
           STUDIO_LITELLM_API_KEY). La ANTHROPIC_API_KEY de este proceso, si existe, NO se envía al proxy:
           el agente recibe la clave de LiteLLM en su lugar.
Los ids de modelo cambian de formato según la plataforma (STUDIO_DEFAULT_MODEL / STUDIO_PLANNING_MODEL):
  anthropic  claude-opus-5-5   (igual en subscription)
  bedrock    us.anthropic.claude-opus-5-5   (perfil de inferencia con prefijo de región: us., eu., apac., global.)
  vertex     claude-opus-5-5
  litellm    el nombre con que el proxy expone el modelo (mejor el oficial, p.ej. claude-opus-5-5: el coste
             de cada tarea se estima por ese nombre y, con un alias, el tope de presupuesto no se aplica)
"""

from __future__ import annotations

from studio.config import Settings, get_settings

PROVIDERS = ("anthropic", "subscription", "bedrock", "vertex", "litellm")


def llm_env(s: Settings | None = None) -> dict[str, str]:
    s = s or get_settings()
    if s.llm_provider == "bedrock":
        env = {"CLAUDE_CODE_USE_BEDROCK": "1"}
        if s.aws_region:
            env["AWS_REGION"] = s.aws_region
        return env
    if s.llm_provider == "vertex":
        return {"CLAUDE_CODE_USE_VERTEX": "1", "CLOUD_ML_REGION": s.vertex_region,
                "ANTHROPIC_VERTEX_PROJECT_ID": s.vertex_project_id}
    if s.llm_provider == "subscription":
        return {"CLAUDE_CODE_OAUTH_TOKEN": s.claude_oauth_token, "ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}
    if s.llm_provider == "litellm":
        key = s.litellm_api_key
        # Las dos cabeceras con la clave del proxy: así la clave real de Anthropic nunca sale hacia él
        return {"ANTHROPIC_BASE_URL": s.litellm_base_url.rstrip("/"), "ANTHROPIC_AUTH_TOKEN": key,
                "ANTHROPIC_API_KEY": key}
    return {}


def check(s: Settings | None = None) -> list[str]:
    """Problemas de configuración (vacío = bien). Los workers los registran al arrancar y no arrancan
    si la plataforma es desconocida o falta el proyecto de Vertex."""
    s = s or get_settings()
    issues: list[str] = []
    if s.llm_provider not in PROVIDERS:
        issues.append(f"ERROR STUDIO_LLM_PROVIDER='{s.llm_provider}' no es uno de {PROVIDERS}")
    if s.llm_provider == "vertex" and not s.vertex_project_id:
        issues.append("ERROR vertex necesita STUDIO_VERTEX_PROJECT_ID")
    if s.llm_provider == "subscription" and not s.claude_oauth_token:
        issues.append("ERROR subscription necesita STUDIO_CLAUDE_OAUTH_TOKEN (genéralo con `claude setup-token`)")
    if s.llm_provider == "litellm":
        if not s.litellm_base_url.startswith(("http://", "https://")):
            issues.append("ERROR litellm necesita STUDIO_LITELLM_BASE_URL (http:// o https://)")
        if not s.litellm_api_key:
            issues.append("ERROR litellm necesita STUDIO_LITELLM_API_KEY")
        for name in ("default_model", "planning_model"):
            if not getattr(s, name).startswith("claude-"):
                issues.append(f"AVISO {name}='{getattr(s, name)}' no es un nombre oficial de Claude: el coste de "
                              "las tareas no se podrá estimar y el tope de presupuesto de la campaña no se aplicará")
    for name in ("default_model", "planning_model"):
        model = getattr(s, name)
        if s.llm_provider == "bedrock" and not (".anthropic." in model or model.startswith(("anthropic.", "arn:"))):
            issues.append(f"AVISO {name}='{model}' no parece un id de Bedrock (p.ej. us.anthropic.claude-opus-5-5)")
        if s.llm_provider != "bedrock" and ".anthropic." in model:
            issues.append(f"AVISO {name}='{model}' es un id de Bedrock pero STUDIO_LLM_PROVIDER={s.llm_provider}")
    if s.llm_provider == "bedrock":
        issues.append("AVISO en Bedrock la herramienta WebSearch del agente no está disponible")
    return issues
