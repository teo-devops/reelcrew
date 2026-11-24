"""Descargas desde internet para importar marcas, a prueba de SSRF.

- Solo https. Se resuelve el DNS y se rechaza cualquier IP privada, loopback, link-local (169.254.x, metadatos
  de la nube), multicast o reservada.
- La conexión va a la IP ya comprobada (no se vuelve a resolver: sin DNS rebinding); el certificado TLS se
  verifica contra el nombre del host (SNI).
- Cada redirección se vuelve a comprobar (máx. 3). Tiempo y bytes acotados. Lista de hosts opcional
  (STUDIO_BRAND_IMPORT_HOSTS).
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from studio.config import get_settings

MAX_REDIRECTS = 3
TIMEOUT_S = 10.0
USER_AGENT = "studio-agents-brand-import/1.0"


class FetchError(ValueError):
    """URL rechazada o descarga fallida (mensaje legible para la persona)."""


@dataclass(frozen=True)
class Fetched:
    url: str
    content: bytes
    content_type: str

    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


def _public_ip(host: str) -> str:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError(f"No se resuelve el host {host}") from e
    ips = {info[4][0] for info in infos}
    for raw in ips:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
        if not ip.is_global or ip.is_multicast:
            raise FetchError(f"{host} apunta a una dirección no pública ({ip}): no se descarga")
    return sorted(ips)[0]


def check_url(url: str) -> tuple[str, str]:
    """(host, ip) de una URL permitida o FetchError."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise FetchError("Solo se importan URLs https")
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password:
        raise FetchError("URL sin host o con credenciales")
    allowed = [h.strip().lower() for h in get_settings().brand_import_hosts.split(",") if h.strip()]
    if allowed and not any(host == h or host.endswith(f".{h}") for h in allowed):
        raise FetchError(f"{host} no está en la lista de hosts permitidos para importar")
    try:
        ipaddress.ip_address(host)
        raise FetchError("Usa un nombre de host, no una IP")
    except ValueError as e:
        if isinstance(e, FetchError):
            raise
    return host, _public_ip(host)


def safe_fetch(url: str, *, max_bytes: int = 2 * 1024 * 1024, accept: tuple[str, ...] = (),
               headers: dict[str, str] | None = None) -> Fetched:
    """Descarga `url` con las protecciones del módulo. `accept`: prefijos de content-type admitidos."""
    current = url
    with httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, verify=True) as client:
        for _ in range(MAX_REDIRECTS + 1):
            host, ip = check_url(current)
            parts = urlsplit(current)
            netloc = f"[{ip}]" if ":" in ip else ip
            if parts.port:
                netloc += f":{parts.port}"
            pinned = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
            req = client.build_request("GET", pinned, headers={"Host": parts.netloc, "User-Agent": USER_AGENT,
                                                               **(headers or {})},
                                       extensions={"sni_hostname": host})
            try:
                resp = client.send(req, stream=True)
            except httpx.HTTPError as e:
                raise FetchError(f"No se pudo descargar {current}: {e}") from e
            try:
                if resp.status_code in (301, 302, 303, 307, 308) and "location" in resp.headers:
                    current = urljoin(current, resp.headers["location"])
                    continue
                if resp.status_code >= 400:
                    raise FetchError(f"{current} respondió {resp.status_code}")
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if accept and not ctype.startswith(accept):
                    raise FetchError(f"{current} es {ctype or 'desconocido'}; se esperaba {', '.join(accept)}")
                body = bytearray()
                for chunk in resp.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise FetchError(f"{current} supera {max_bytes // 1024} KB")
                return Fetched(url=current, content=bytes(body), content_type=ctype)
            finally:
                resp.close()
    raise FetchError(f"Demasiadas redirecciones desde {url}")
