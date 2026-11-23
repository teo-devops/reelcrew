"""Dónde corre Claude para los agentes: API de Anthropic, Amazon Bedrock o Google Cloud (Vertex).

El Agent SDK lanza el CLI de Claude Code, que elige plataforma por variables de entorno:
  bedrock: CLAUDE_CODE_USE_BEDROCK=1 (+ AWS_REGION; credenciales por la cadena estándar de AWS:
           rol de la instancia/pod (IRSA), perfil o AWS_BEARER_TOKEN_BEDROCK)
  vertex:  CLAUDE_CODE_USE_VERTEX=1 + CLOUD_ML_REGION + ANTHROPIC_VERTEX_PROJECT_ID
           (credenciales por Application Default Credentials / Workload Identity)
Los ids de modelo cambian de formato según la plataforma (STUDIO_DEFAULT_MODEL / STUDIO_PLANNING_MODEL):
  anthropic  claude-opus-5-5
  bedrock    us.anthropic.claude-opus-5-5   (perfil de inferencia con prefijo de región: us., eu., apac., global.)
  vertex     claude-opus-5-5
"""

from __future__ import annotations

from studio.config import Settings, get_settings

PROVIDERS = ("anthropic", "bedrock", "vertex")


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
    for name in ("default_model", "planning_model"):
        model = getattr(s, name)
        if s.llm_provider == "bedrock" and not (".anthropic." in model or model.startswith(("anthropic.", "arn:"))):
            issues.append(f"AVISO {name}='{model}' no parece un id de Bedrock (p.ej. us.anthropic.claude-opus-5-5)")
        if s.llm_provider != "bedrock" and ".anthropic." in model:
            issues.append(f"AVISO {name}='{model}' es un id de Bedrock pero STUDIO_LLM_PROVIDER={s.llm_provider}")
    if s.llm_provider == "bedrock":
        issues.append("AVISO en Bedrock la herramienta WebSearch del agente no está disponible")
    return issues
