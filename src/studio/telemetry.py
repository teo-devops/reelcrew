"""Trazas OpenTelemetry: una traza por campaña que une Temporal (workflows/activities) y los agentes.

- Los procesos Python (API, workers) exportan sus spans con `setup_tracing()`.
- Temporal propaga el contexto entre cliente, workflows y activities con `TracingInterceptor`.
- El CLI del Agent SDK hereda el contexto (TRACEPARENT) del span activo y exporta sus propios spans
  (`claude_code.interaction`, `claude_code.llm_request`, `claude_code.tool`) con `agent_env()`.

Backend por defecto: Langfuse (endpoint OTLP `/api/public/otel`, auth básica con sus claves).
Sin `STUDIO_OTEL_ENDPOINT` todo esto es un no-op.
"""

from __future__ import annotations

import base64
import logging
from typing import Any
from urllib.parse import quote

from studio.config import Settings, get_settings

log = logging.getLogger("studio.telemetry")
_configured = False


def _auth_header(s: Settings) -> str:
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        return ""
    token = base64.b64encode(f"{s.langfuse_public_key}:{s.langfuse_secret_key}".encode()).decode()
    return f"Basic {token}"


def enabled(s: Settings | None = None) -> bool:
    return bool((s or get_settings()).otel_endpoint)


def setup_tracing(service_name: str) -> None:
    """Configura el TracerProvider global del proceso (idempotente)."""
    global _configured
    s = get_settings()
    if _configured or not enabled(s):
        return
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    headers = {"Authorization": _auth_header(s)} if _auth_header(s) else {}
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(
        OTLPSpanExporter(endpoint=f"{s.otel_endpoint.rstrip('/')}/v1/traces", headers=headers)))
    trace.set_tracer_provider(provider)
    _configured = True
    log.info("OpenTelemetry -> %s (service=%s)", s.otel_endpoint, service_name)


def interceptors() -> list[Any]:
    """Interceptores de Temporal (cliente y workers) para propagar la traza. Vacío si OTel está off."""
    if not enabled():
        return []
    from temporalio.contrib.opentelemetry import TracingInterceptor
    return [TracingInterceptor()]


def agent_env(attrs: dict[str, str]) -> dict[str, str]:
    """Variables para el CLI del Agent SDK. Se fusionan sobre el entorno heredado (ClaudeAgentOptions.env)."""
    s = get_settings()
    if not enabled(s):
        return {}
    env = {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "CLAUDE_CODE_ENHANCED_TELEMETRY_BETA": "1",      # trazas (beta)
        "OTEL_TRACES_EXPORTER": "otlp",
        "OTEL_METRICS_EXPORTER": "none",                  # Langfuse solo ingiere trazas
        "OTEL_LOGS_EXPORTER": "none",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
        "OTEL_EXPORTER_OTLP_ENDPOINT": s.otel_endpoint.rstrip("/"),
        "OTEL_SERVICE_NAME": "studio-agent",
        "OTEL_RESOURCE_ATTRIBUTES": ",".join(f"{k}={quote(str(v), safe='')}" for k, v in attrs.items() if v),
    }
    if (h := _auth_header(s)):
        env["OTEL_EXPORTER_OTLP_HEADERS"] = f"Authorization={quote(h, safe='')}"
    if s.otel_log_content:
        env |= {"OTEL_LOG_USER_PROMPTS": "1", "OTEL_LOG_TOOL_DETAILS": "1"}
    return env


def current_trace_id() -> str:
    """Trace id (hex) del span activo, o '' si no hay."""
    try:
        from opentelemetry import trace
        ctx = trace.get_current_span().get_span_context()
        return format(ctx.trace_id, "032x") if ctx.is_valid else ""
    except Exception:  # noqa: BLE001
        return ""


def trace_url(trace_id: str) -> str:
    s = get_settings()
    if not (trace_id and enabled(s)):
        return ""
    return f"{s.langfuse_url.rstrip('/')}/project/{s.langfuse_project_id}/traces/{trace_id}"
