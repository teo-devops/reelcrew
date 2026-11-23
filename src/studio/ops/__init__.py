"""Operación de la plataforma: diagnóstico determinista para personas (CLI y web) y para la IA (MCP).

Una sola fuente de verdad que usan `studio-doctor`, la API (`/ops/*`) y el MCP `studio-ops`:

    checks.py    salud de dependencias, configuración, LLM y proveedores (sin Temporal ni lakeFS también)
    temporal.py  colas (¿hay worker escuchando? ¿cuánto espera?), workflows atascados y por qué falló uno

Todo es de solo lectura. Las comprobaciones miden con herramientas (regla 3 del proyecto), nunca
muestran secretos y cada fallo trae una pista de arreglo (`hint`) que entiende tanto una persona como
un agente.
"""

from studio.ops.checks import Check, Report, run_checks

__all__ = ["Check", "Report", "run_checks"]
