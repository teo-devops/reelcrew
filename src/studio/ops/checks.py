"""Comprobaciones de salud de una instalación de studio-agents.

Cada comprobación devuelve uno o varios `Check` con estado ok | warn | fail | skip, un resumen, el
detalle medido y una pista (`hint`) de cómo arreglarlo. Nunca lanzan: un fallo de red es un `fail`.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from studio.config import Settings, get_settings

Status = Literal["ok", "warn", "fail", "skip"]
Area = Literal["config", "llm", "temporal", "storage", "database", "observability", "workers", "providers"]
RANK: dict[str, int] = {"ok": 0, "skip": 0, "warn": 1, "fail": 2}
TIMEOUT_S = 4.0
REMOTE_TIMEOUT_S = 30.0


class Check(BaseModel):
    id: str
    area: Area
    status: Status
    summary: str
    detail: dict[str, Any] = Field(default_factory=dict)
    hint: str = ""


class Report(BaseModel):
    status: Status
    at: str
    duration_ms: int
    counts: dict[str, int]
    checks: list[Check]

    def failing(self) -> list[Check]:
        return [c for c in self.checks if c.status in ("warn", "fail")]


def worst(checks: list[Check]) -> Status:
    if not checks:
        return "ok"
    top = max(checks, key=lambda c: RANK[c.status]).status
    return "ok" if top == "skip" else top


# ------------------------------------------------------------------ configuración (sin red)
def check_config(s: Settings) -> list[Check]:
    """Los YAML de config/ cargan y se referencian bien entre sí."""
    from studio.platforms import capabilities, platforms, routing

    out: list[Check] = []
    try:
        caps, routes, plats = capabilities(), routing(), platforms()
    except Exception as e:  # noqa: BLE001
        return [
            Check(
                id="config.load",
                area="config",
                status="fail",
                summary="No se pudo cargar config/",
                detail={"error": str(e)},
                hint="Revisa la sintaxis YAML de config/*.yaml",
            )
        ]
    out.append(
        Check(
            id="config.load",
            area="config",
            status="ok",
            summary="config/ carga",
            detail={"capabilities": len(caps), "roles": len(routes.get("roles", {})), "platforms": len(plats)},
        )
    )

    problems: list[str] = []
    for cap, c in caps.items():
        if c.get("default_provider") not in c.get("providers", {}):
            problems.append(f"{cap}: default_provider '{c.get('default_provider')}' no está en providers")
        ov = (c.get("overflow") or {}).get("provider")
        if ov and ov not in c.get("providers", {}):
            problems.append(f"{cap}: overflow '{ov}' no está en providers")
    agents_dir = s.repo_root / ".claude" / "agents"
    for role, r in (routes.get("roles") or {}).items():
        if not (agents_dir / f"{role}.md").exists():
            problems.append(f"rol '{role}' de routing.yaml sin .claude/agents/{role}.md")
        for cap, prov in ((r or {}).get("providers") or {}).items():
            if prov not in caps.get(cap, {}).get("providers", {}):
                problems.append(f"rol '{role}': proveedor '{prov}' no existe en {cap}")
    out.append(
        Check(
            id="config.references",
            area="config",
            status="fail" if problems else "ok",
            summary=f"{len(problems)} referencias rotas" if problems else "Referencias entre ficheros correctas",
            detail={"problems": problems},
            hint="Corrige los nombres en config/capabilities.yaml o config/routing.yaml" if problems else "",
        )
    )

    try:
        from studio.gfx.templates import list_overlay_templates
        from studio.integrations.templates import list_templates

        gen, ovl = list_templates(), list_overlay_templates()
        bad = [
            f"{n}: prefiere '{t['preferred_provider']}', que no implementa"
            for n, t in gen.items()
            if t["preferred_provider"]
            and not any(
                caps.get(f"gen.{t['family']}", {})
                .get("providers", {})
                .get(t["preferred_provider"], {})
                .get("templates")
                == impl
                for impl in t["implementations"]
            )
        ]
        out.append(
            Check(
                id="config.templates",
                area="config",
                status="warn" if bad else "ok",
                summary=f"{len(gen)} plantillas de generación, {len(ovl)} de grafismo",
                detail={"generation": sorted(gen), "overlay": sorted(ovl), "problems": bad},
                hint="Ajusta `provider` en el manifest.yaml de la plantilla" if bad else "",
            )
        )
    except Exception as e:  # noqa: BLE001
        out.append(
            Check(
                id="config.templates",
                area="config",
                status="fail",
                summary="Plantillas ilegibles",
                detail={"error": str(e)},
                hint="Revisa workflows/*/<plantilla>/manifest.yaml",
            )
        )
    return out


def check_llm(s: Settings) -> list[Check]:
    from studio import llm

    issues = llm.check(s)
    creds = {
        "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "subscription": bool(s.claude_oauth_token),
        "bedrock": bool(
            os.environ.get("AWS_ACCESS_KEY_ID")
            or os.environ.get("AWS_PROFILE")
            or os.environ.get("AWS_ROLE_ARN")
            or os.environ.get("AWS_WEB_IDENTITY_TOKEN_FILE")
        ),
        "vertex": bool(os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or s.vertex_project_id),
        "litellm": bool(s.litellm_api_key),
    }.get(s.llm_provider, False)
    errors = [i for i in issues if i.startswith("ERROR")]
    status: Status = "fail" if errors else "warn" if (issues or not creds) else "ok"
    hint = ""
    if errors:
        hint = "; ".join(errors)
    elif not creds:
        hint = {
            "anthropic": "Define ANTHROPIC_API_KEY en los workers que ejecutan agentes",
            "subscription": "Define STUDIO_CLAUDE_OAUTH_TOKEN (claude setup-token) en los workers que ejecutan agentes",
            "bedrock": "Da credenciales de AWS al worker (rol IRSA/Pod Identity o AWS_PROFILE)",
            "vertex": "Da credenciales de GCP (Workload Identity o GOOGLE_APPLICATION_CREDENTIALS)",
            "litellm": "Define STUDIO_LITELLM_API_KEY (clave virtual del proxy) en los workers que ejecutan agentes",
        }.get(s.llm_provider, "")
    return [
        Check(
            id="llm.config",
            area="llm",
            status=status,
            summary=f"LLM vía {s.llm_provider} · {s.default_model} / {s.planning_model}",
            detail={"provider": s.llm_provider, "credentials_in_this_process": creds, "issues": issues},
            hint=hint,
        )
    ]


def check_providers(s: Settings) -> list[Check]:
    """Cada capacidad tiene al menos un proveedor configurado en esta instalación."""
    from studio.platforms import capabilities, provider_available

    out = []
    for cap, c in capabilities().items():
        avail = [p for p, spec in c.get("providers", {}).items() if provider_available(spec)]
        default_ok = c.get("default_provider") in avail
        status: Status = "ok" if default_ok else "warn" if avail else "fail"
        out.append(
            Check(
                id=f"providers.{cap}",
                area="providers",
                status=status,
                summary=f"{cap}: {len(avail)} de {len(c.get('providers', {}))} proveedores configurados",
                detail={"available": avail, "default": c.get("default_provider")},
                hint=""
                if default_ok
                else f"Configura el proveedor por defecto de {cap} o los ajustes `requires` de otro "
                "(config/capabilities.yaml)",
            )
        )
    return out


# ------------------------------------------------------------------ dependencias (red)
async def _http(url: str, **kw: Any) -> httpx.Response:
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as c:
        return await c.get(url, **kw)


async def check_lakefs(s: Settings) -> list[Check]:
    base = s.lakefs_endpoint.rstrip("/")
    try:
        r = await _http(f"{base}/api/v1/healthcheck")
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}")
    except Exception as e:  # noqa: BLE001
        return [
            Check(
                id="storage.lakefs",
                area="storage",
                status="fail",
                summary="lakeFS no responde",
                detail={"endpoint": base, "error": str(e)},
                hint="Arranca lakeFS (make up en compose) o revisa STUDIO_LAKEFS_ENDPOINT",
            )
        ]
    out = [
        Check(id="storage.lakefs", area="storage", status="ok", summary="lakeFS responde", detail={"endpoint": base})
    ]
    try:
        r = await _http(f"{base}/api/v1/repositories/{s.lakefs_repo}", auth=(s.lakefs_access_key, s.lakefs_secret_key))
        ok = r.status_code == 200
        out.append(
            Check(
                id="storage.lakefs_repo",
                area="storage",
                status="ok" if ok else "fail",
                summary=f"Repositorio '{s.lakefs_repo}' "
                + ("existe" if ok else f"no accesible (HTTP {r.status_code})"),
                detail={"repo": s.lakefs_repo, "http": r.status_code},
                hint="" if ok else "Crea el repositorio con `make init` o revisa las claves de lakeFS",
            )
        )
    except Exception as e:  # noqa: BLE001
        out.append(
            Check(
                id="storage.lakefs_repo",
                area="storage",
                status="fail",
                summary="No se pudo consultar el repositorio",
                detail={"error": str(e)},
            )
        )
    return out


async def check_s3(s: Settings) -> list[Check]:
    try:
        r = await _http(s.s3_endpoint)
        return [
            Check(
                id="storage.s3",
                area="storage",
                status="ok",
                summary="Almacenamiento S3 responde",
                detail={"endpoint": s.s3_endpoint, "http": r.status_code},
            )
        ]
    except Exception as e:  # noqa: BLE001
        return [
            Check(
                id="storage.s3",
                area="storage",
                status="fail",
                summary="S3 no responde",
                detail={"endpoint": s.s3_endpoint, "error": str(e)},
                hint="Arranca el almacenamiento (SeaweedFS en compose) o revisa STUDIO_S3_ENDPOINT",
            )
        ]


async def check_database(s: Settings) -> list[Check]:
    import psycopg

    try:
        async with await psycopg.AsyncConnection.connect(s.database_url, connect_timeout=int(TIMEOUT_S)) as conn:
            await conn.execute("select 1")
        return [Check(id="database.postgres", area="database", status="ok", summary="Postgres responde")]
    except Exception as e:  # noqa: BLE001
        return [
            Check(
                id="database.postgres",
                area="database",
                status="fail",
                summary="Postgres no responde",
                detail={"error": str(e).splitlines()[0] if str(e) else type(e).__name__},
                hint="Arranca Postgres o revisa STUDIO_DATABASE_URL (sin él no hay actividad en vivo)",
            )
        ]


async def check_litellm_auth(s: Settings) -> list[Check]:
    """¿Acepta el proxy LiteLLM su clave y expone los modelos configurados? Lista modelos, no genera nada."""
    base = s.litellm_base_url.rstrip("/")
    if not base or not s.litellm_api_key:
        return [Check(id="llm.auth", area="llm", status="skip",
                      summary="LiteLLM no comprobado (falta STUDIO_LITELLM_BASE_URL o STUDIO_LITELLM_API_KEY)")]
    try:
        r = await _http(f"{base}/v1/models", headers={"Authorization": f"Bearer {s.litellm_api_key}"})
    except Exception as e:  # noqa: BLE001
        return [Check(id="llm.auth", area="llm", status="warn", summary="No se pudo contactar con el proxy LiteLLM",
                      detail={"base_url": base, "error": str(e) or type(e).__name__},
                      hint="Revisa STUDIO_LITELLM_BASE_URL y que los pods lleguen a esa dirección "
                           "(en kind, localhost es el propio pod: usa la IP o el nombre de la máquina)")]
    if 300 <= r.status_code < 400:
        location = r.headers.get("location", "")
        sso = location.split("?", 1)[0]
        return [Check(id="llm.auth", area="llm", status="fail",
                      summary=f"Un login delante del proxy LiteLLM redirige las llamadas (HTTP {r.status_code}); "
                              "la clave no llega a comprobarse",
                      detail={"http": r.status_code, "base_url": base, "redirect": sso},
                      hint="El proxy está tras un acceso SSO (p. ej. Cloudflare Access): conecta la máquina a la "
                           "red/VPN corporativa (o WARP) desde la que se permite, o pide un token de servicio "
                           "para llamadas máquina a máquina")]
    if r.status_code != 200:
        return [Check(id="llm.auth", area="llm", status="fail",
                      summary=f"LiteLLM rechaza la clave (HTTP {r.status_code})",
                      detail={"http": r.status_code, "base_url": base, "key_length": len(s.litellm_api_key)},
                      hint="Pon una clave virtual válida de tu LiteLLM en STUDIO_LITELLM_API_KEY; "
                           "en kind: en .env y vuelve a ejecutar make kind-up")]
    try:
        models = {m.get("id") for m in r.json().get("data", [])}
    except ValueError:
        models = set()
    missing = sorted({s.default_model, s.planning_model} - models) if models else []
    if missing:
        return [Check(id="llm.auth", area="llm", status="fail",
                      summary=f"LiteLLM acepta la clave pero no expone {', '.join(missing)}",
                      detail={"base_url": base, "missing": missing, "available": sorted(m for m in models if m)[:30]},
                      hint="Ajusta STUDIO_DEFAULT_MODEL / STUDIO_PLANNING_MODEL a modelos que tu LiteLLM exponga")]
    return [Check(id="llm.auth", area="llm", status="ok", summary="LiteLLM acepta la clave y expone los modelos",
                  detail={"base_url": base})]


async def check_subscription_auth(s: Settings) -> list[Check]:
    """¿Acepta Anthropic el token de la suscripción? Misma petición barata que con la clave (listar modelos), con el
    token OAuth como Bearer. No dice cuánta cuota queda: eso solo se ve al trabajar (y en claude.ai)."""
    token = s.claude_oauth_token
    if not token:
        return [Check(id="llm.auth", area="llm", status="skip",
                      summary="Token de la suscripción no comprobado (vacío)")]
    try:
        r = await _http("https://api.anthropic.com/v1/models",
                        headers={"authorization": f"Bearer {token}", "anthropic-version": "2023-06-01",
                                 "anthropic-beta": "oauth-2025-04-20"})
    except Exception as e:  # noqa: BLE001
        return [Check(id="llm.auth", area="llm", status="warn", summary="No se pudo contactar con la API de Anthropic",
                      detail={"error": str(e) or type(e).__name__},
                      hint="Revisa la salida a internet / DNS de este proceso (en kind: KIND_DNS)")]
    if r.status_code == 200:
        return [Check(id="llm.auth", area="llm", status="ok", summary="Anthropic acepta el token de la suscripción")]
    return [Check(id="llm.auth", area="llm", status="fail",
                  summary=f"Anthropic rechaza el token de la suscripción (HTTP {r.status_code})",
                  detail={"http": r.status_code, "token_length": len(token)},
                  hint="Genera otro con `claude setup-token` y ponlo en STUDIO_CLAUDE_OAUTH_TOKEN (en kind: en .env "
                  "y vuelve a ejecutar make kind-up)")]


async def check_llm_auth(s: Settings) -> list[Check]:
    """¿Acepta Anthropic la clave de este proceso? Una petición barata (listar modelos), sin generar nada.
    Con LiteLLM se comprueba el proxy; en Bedrock/Vertex la credencial la da la identidad de la nube."""
    if s.llm_provider == "litellm":
        return await check_litellm_auth(s)
    if s.llm_provider == "subscription":
        return await check_subscription_auth(s)
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if s.llm_provider != "anthropic" or not key:
        return [
            Check(
                id="llm.auth",
                area="llm",
                status="skip",
                summary="Clave de Anthropic no comprobada (otro proveedor o sin clave en este proceso)",
            )
        ]
    try:
        r = await _http(
            "https://api.anthropic.com/v1/models", headers={"x-api-key": key, "anthropic-version": "2023-06-01"}
        )
    except Exception as e:  # noqa: BLE001
        return [
            Check(
                id="llm.auth",
                area="llm",
                status="warn",
                summary="No se pudo contactar con la API de Anthropic",
                detail={"error": str(e) or type(e).__name__},
                hint="Revisa la salida a internet / DNS de este proceso (en kind: KIND_DNS)",
            )
        ]
    if r.status_code == 200:
        return [Check(id="llm.auth", area="llm", status="ok", summary="Anthropic acepta la clave")]
    return [
        Check(
            id="llm.auth",
            area="llm",
            status="fail",
            summary=f"Anthropic rechaza la clave (HTTP {r.status_code})",
            detail={"http": r.status_code, "key_length": len(key)},
            hint="Pon una ANTHROPIC_API_KEY válida (console.anthropic.com) en el secreto de los workers; "
            "en kind: en .env y vuelve a ejecutar make kind-up",
        )
    ]


async def check_observability(s: Settings) -> list[Check]:
    if not s.otel_endpoint:
        return [
            Check(
                id="observability.otel",
                area="observability",
                status="warn",
                summary="Trazas desactivadas",
                hint="Define STUDIO_OTEL_ENDPOINT (Langfuse u otro OTLP) para poder seguir a cada agente",
            )
        ]
    try:
        await _http(s.otel_endpoint)
        return [
            Check(
                id="observability.otel",
                area="observability",
                status="ok",
                summary="Backend de trazas responde",
                detail={"endpoint": s.otel_endpoint},
            )
        ]
    except Exception as e:  # noqa: BLE001
        return [
            Check(
                id="observability.otel",
                area="observability",
                status="warn",
                summary="Backend de trazas no responde",
                detail={"endpoint": s.otel_endpoint, "error": str(e)},
                hint="Revisa Langfuse / STUDIO_OTEL_ENDPOINT",
            )
        ]


async def check_temporal(s: Settings) -> list[Check]:
    """Conexión a Temporal y, si conecta, salud de las colas (workers escuchando y trabajo en espera)."""
    from studio.ops.temporal import client_or_none, queue_checks

    client, err = await client_or_none()
    if client is None:
        return [
            Check(
                id="temporal.connect",
                area="temporal",
                status="fail",
                summary="Temporal no responde",
                detail={"address": s.temporal_address, "namespace": s.temporal_namespace, "error": err},
                hint="Arranca Temporal o revisa STUDIO_TEMPORAL_ADDRESS / TLS / namespace",
            ),
            Check(id="workers", area="workers", status="skip", summary="Sin Temporal no se pueden ver las colas"),
        ]
    return [
        Check(
            id="temporal.connect",
            area="temporal",
            status="ok",
            summary="Temporal responde",
            detail={"address": s.temporal_address, "namespace": s.temporal_namespace},
        ),
        *await queue_checks(client),
    ]


# ------------------------------------------------------------------ informe
SYNC: list[Callable[[Settings], list[Check]]] = [check_config, check_llm, check_providers]
ASYNC: list[Callable[[Settings], Awaitable[list[Check]]]] = [
    check_temporal,
    check_lakefs,
    check_s3,
    check_database,
    check_observability,
    check_llm_auth,
]


async def run_checks(areas: set[str] | None = None, settings: Settings | None = None) -> Report:
    """Todas las comprobaciones (o solo las de `areas`) en paralelo, con tiempo acotado."""
    s = settings or get_settings()
    t0 = time.monotonic()
    checks: list[Check] = []
    for fn in SYNC:
        try:
            checks += fn(s)
        except Exception as e:  # noqa: BLE001
            checks.append(
                Check(
                    id=fn.__name__,
                    area="config",
                    status="fail",
                    summary="La comprobación falló",
                    detail={"error": str(e)},
                )
            )

    async def guarded(fn: Callable[[Settings], Awaitable[list[Check]]]) -> list[Check]:
        try:
            return await asyncio.wait_for(fn(s), timeout=TIMEOUT_S * 4)
        except Exception as e:  # noqa: BLE001
            return [
                Check(
                    id=fn.__name__.removeprefix("check_"),
                    area="config",
                    status="fail",
                    summary="La comprobación no terminó",
                    detail={"error": str(e) or type(e).__name__},
                )
            ]

    for res in await asyncio.gather(*(guarded(fn) for fn in ASYNC)):
        checks += res
    if areas:
        checks = [c for c in checks if c.area in areas]
    counts = {k: sum(c.status == k for c in checks) for k in ("ok", "warn", "fail", "skip")}
    return Report(
        status=worst(checks),
        at=datetime.now(UTC).isoformat(),
        duration_ms=int((time.monotonic() - t0) * 1000),
        counts=counts,
        checks=checks,
    )


async def report_from_api(url: str) -> Report | None:
    """El diagnóstico tal como lo ve el despliegue (GET <api>/ops/health), o None si no responde."""
    if not url:
        return None
    try:
        # Más margen que una comprobación suelta: la API ejecuta TODAS (en frío, tras un reinicio, tarda más)
        async with httpx.AsyncClient(timeout=REMOTE_TIMEOUT_S) as c:
            r = await c.get(f"{url.rstrip('/')}/ops/health")
        return Report.model_validate(r.json()) if r.status_code == 200 else None
    except Exception:  # noqa: BLE001 - sin API se diagnostica desde este proceso
        return None


async def diagnose(
    prefer: Literal["auto", "api", "local"] = "auto", areas: set[str] | None = None
) -> tuple[Report, str]:
    """Informe y su origen: «api <url>» (lo que ven los pods) o «local» (este proceso).

    auto: la API si responde; si no, local. Así la IA y la CLI diagnostican la instalación y no el
    portátil desde el que se consulta (que no tiene las claves ni las direcciones internas).
    """
    s = get_settings()
    if prefer != "local":
        rep = await report_from_api(s.ops_api_url)
        if rep is not None:
            if areas:
                rep.checks = [c for c in rep.checks if c.area in areas]
                rep.counts = {k: sum(c.status == k for c in rep.checks) for k in ("ok", "warn", "fail", "skip")}
                rep.status = worst(rep.checks)
            return rep, f"api {s.ops_api_url}"
        if prefer == "api":
            raise RuntimeError(f"La API {s.ops_api_url} no responde en /ops/health")
    return await run_checks(areas, s), "local"
