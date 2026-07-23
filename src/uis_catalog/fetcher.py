"""Cliente HTTP responsable.

Reglas implementadas (ver README para el detalle completo):

- HTTP/1.1 por defecto, HTTP/2 desactivado (`settings.http2 = False`) para
  reducir los 421 observados entre subdominios de uis.edu.co.
- Una solicitud simultanea por dominio y una pausa configurable entre
  solicitudes al mismo dominio (`request_delay_seconds`).
- Timeout configurable y maximo dos reintentos en errores transitorios.
- Un dominio se pausa temporalmente tras varios errores consecutivos.
- HEAD primero; si no esta permitido, GET en streaming leyendo solo una
  muestra inicial (no se descarga el cuerpo completo salvo pedido explicito).
- Manejo dedicado de 421 (ver `_handle_421`).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx

from uis_catalog.models import AccessStatus
from uis_catalog.robots import RobotsCache

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}

# Extensiones de documento que NUNCA deberian resolver a text/html. Algunos
# servidores (WAF/CDN) responden HEAD con un content-type generico de HTML
# aunque el GET real sirva el archivo correcto (visto en uis.edu.co para
# rutas /wp-content/uploads/*.pdf). Cuando pasa esto, no confiamos en el
# content-type de HEAD y forzamos el mismo fallback a GET en streaming que
# se usa cuando HEAD no esta permitido (405/501).
_NON_HTML_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt", ".zip"}


def _looks_like_unreliable_head(url: str, content_type: str | None) -> bool:
    if not content_type or "html" not in content_type.split(";")[0].strip().lower():
        return False
    suffix = Path(unquote(urlsplit(url).path)).suffix.lower()
    return suffix in _NON_HTML_EXTENSIONS


@dataclass
class FetchOutcome:
    url: str
    url_final: str
    status_code: int | None
    content_type: str | None
    content_disposition: str | None
    content_length: int | None
    initial_bytes: bytes
    html_text: str | None
    access_status: AccessStatus
    error_message: str | None
    attempts: int
    fetched_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class _DomainThrottle:
    """Aplica 1 solicitud concurrente + pausa minima por dominio, y un
    circuit breaker que pausa el dominio tras N errores consecutivos."""

    def __init__(self, *, delay_seconds: float, max_consecutive_errors: int) -> None:
        self._delay = delay_seconds
        self._max_errors = max_consecutive_errors
        self._locks: dict[str, threading.Lock] = {}
        self._last_request: dict[str, float] = {}
        self._consecutive_errors: dict[str, int] = {}
        self._paused_domains: set[str] = set()
        self._guard = threading.Lock()

    def lock_for(self, domain: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(domain, threading.Lock())

    def wait_turn(self, domain: str) -> None:
        last = self._last_request.get(domain)
        if last is not None:
            elapsed = time.monotonic() - last
            remaining = self._delay - elapsed
            if remaining > 0:
                time.sleep(remaining)
        self._last_request[domain] = time.monotonic()

    def is_paused(self, domain: str) -> bool:
        return domain in self._paused_domains

    def record_result(self, domain: str, *, success: bool) -> None:
        if success:
            self._consecutive_errors[domain] = 0
            return
        count = self._consecutive_errors.get(domain, 0) + 1
        self._consecutive_errors[domain] = count
        if count >= self._max_errors:
            if domain not in self._paused_domains:
                logger.warning(
                    "Dominio %s pausado temporalmente tras %d errores consecutivos", domain, count
                )
            self._paused_domains.add(domain)


class Fetcher:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout: float = 30.0,
        max_retries: int = 2,
        delay_seconds: float = 3.0,
        max_consecutive_errors: int = 3,
        http2: bool = False,
        respect_robots_txt: bool = True,
        max_probe_bytes: int = 65536,
    ) -> None:
        self._user_agent = user_agent
        self._timeout = timeout
        self._max_retries = max_retries
        self._http2 = http2
        self._max_probe_bytes = max_probe_bytes
        self._throttle = _DomainThrottle(
            delay_seconds=delay_seconds, max_consecutive_errors=max_consecutive_errors
        )
        self._robots = RobotsCache(user_agent=user_agent, timeout=timeout, enabled=respect_robots_txt)
        self._client = httpx.Client(
            http1=True,
            http2=http2,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": user_agent},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @staticmethod
    def _domain(url: str) -> str:
        return (urlsplit(url).hostname or "").lower()

    def is_domain_paused(self, domain: str) -> bool:
        return self._throttle.is_paused(domain)

    def robots_allows(self, url: str) -> bool:
        return self._robots.can_fetch(url)

    def _classify_status(self, status_code: int) -> AccessStatus:
        if status_code == 403:
            return AccessStatus.FORBIDDEN
        if status_code == 404:
            return AccessStatus.NOT_FOUND
        if status_code == 421:
            return AccessStatus.MISDIRECTED
        if status_code == 429:
            return AccessStatus.RATE_LIMITED
        if 500 <= status_code < 600:
            return AccessStatus.SERVER_ERROR
        if 300 <= status_code < 400:
            return AccessStatus.REDIRECTED
        if 200 <= status_code < 300:
            return AccessStatus.AVAILABLE
        return AccessStatus.UNKNOWN

    def _classify_response(self, response: httpx.Response) -> AccessStatus:
        """Como `_classify_status`, pero distingue AVAILABLE de REDIRECTED
        cuando httpx siguio automaticamente una o mas redirecciones hasta
        llegar a un 2xx final (`response.history` no esta vacio)."""
        status = self._classify_status(response.status_code)
        if status == AccessStatus.AVAILABLE and response.history:
            return AccessStatus.REDIRECTED
        return status

    def _empty_outcome(
        self, url: str, access_status: AccessStatus, error_message: str, attempts: int
    ) -> FetchOutcome:
        return FetchOutcome(
            url=url,
            url_final=url,
            status_code=None,
            content_type=None,
            content_disposition=None,
            content_length=None,
            initial_bytes=b"",
            html_text=None,
            access_status=access_status,
            error_message=error_message,
            attempts=attempts,
        )

    def _handle_421(self, url: str) -> httpx.Response | None:
        """Dance para 421 Misdirected Request:

        1. HTTP/2 ya esta desactivado a nivel de cliente.
        2. Se abre una conexion nueva y aislada para este host.
        3. Un unico intento adicional con `Connection: close`.
        4. Si persiste, se abandona (no se reintenta indefinidamente).
        """
        try:
            with httpx.Client(http1=True, http2=False, timeout=self._timeout) as fresh_client:
                response = fresh_client.get(
                    url,
                    headers={"User-Agent": self._user_agent, "Connection": "close"},
                    follow_redirects=True,
                )
                return response
        except httpx.HTTPError as exc:
            logger.info("Reintento de 421 para %s tambien fallo: %s", url, exc)
            return None

    def probe(self, url: str) -> FetchOutcome:
        """Verifica un recurso sin descargar su cuerpo completo.

        Intenta HEAD primero; si el servidor no lo admite (405/501) o no
        responde con datos utiles, hace un GET en streaming leyendo solo
        `max_probe_bytes` para inferir tipo/tamano y luego cierra la conexion.
        """
        domain = self._domain(url)
        if self._throttle.is_paused(domain):
            return self._empty_outcome(url, AccessStatus.UNKNOWN, "dominio pausado por errores previos", 0)

        lock = self._throttle.lock_for(domain)
        with lock:
            return self._probe_locked(url, domain)

    def _probe_locked(self, url: str, domain: str) -> FetchOutcome:
        attempts = 0
        last_exc: Exception | None = None

        while attempts <= self._max_retries:
            attempts += 1
            self._throttle.wait_turn(domain)
            try:
                response = self._client.head(url)
                head_unreliable = _looks_like_unreliable_head(url, response.headers.get("content-type"))
                if response.status_code in (405, 501) or head_unreliable:
                    outcome = self._probe_via_get(url, domain, attempts)
                    success = outcome.access_status in (AccessStatus.AVAILABLE, AccessStatus.REDIRECTED)
                    self._throttle.record_result(domain, success=success)
                    return outcome

                if response.status_code == 421:
                    retried = self._handle_421(url)
                    if retried is not None:
                        response = retried
                    else:
                        self._throttle.record_result(domain, success=False)
                        return self._empty_outcome(url, AccessStatus.MISDIRECTED, "HTTP 421 persistente", attempts)

                access_status = self._classify_response(response)
                success = access_status in (AccessStatus.AVAILABLE, AccessStatus.REDIRECTED)
                self._throttle.record_result(domain, success=success)

                content_length = response.headers.get("content-length")
                return FetchOutcome(
                    url=url,
                    url_final=str(response.url),
                    status_code=response.status_code,
                    content_type=response.headers.get("content-type"),
                    content_disposition=response.headers.get("content-disposition"),
                    content_length=int(content_length) if content_length and content_length.isdigit() else None,
                    initial_bytes=b"",
                    html_text=None,
                    access_status=access_status,
                    error_message=None,
                    attempts=attempts,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                self._throttle.record_result(domain, success=False)
            except httpx.HTTPError as exc:
                last_exc = exc
                self._throttle.record_result(domain, success=False)

        return self._empty_outcome(
            url,
            self._error_to_status(last_exc),
            str(last_exc) if last_exc else "error desconocido",
            attempts,
        )

    def _probe_via_get(self, url: str, domain: str, attempts: int) -> FetchOutcome:
        try:
            with self._client.stream("GET", url) as response:
                if response.status_code == 421:
                    retried = self._handle_421(url)
                    if retried is None:
                        return self._empty_outcome(url, AccessStatus.MISDIRECTED, "HTTP 421 persistente", attempts)
                    access_status = self._classify_response(retried)
                    return FetchOutcome(
                        url=url,
                        url_final=str(retried.url),
                        status_code=retried.status_code,
                        content_type=retried.headers.get("content-type"),
                        content_disposition=retried.headers.get("content-disposition"),
                        content_length=None,
                        initial_bytes=retried.content[: self._max_probe_bytes],
                        html_text=None,
                        access_status=access_status,
                        error_message=None,
                        attempts=attempts,
                    )

                initial_bytes = b""
                for chunk in response.iter_bytes(chunk_size=self._max_probe_bytes):
                    initial_bytes = chunk[: self._max_probe_bytes]
                    break

                content_length = response.headers.get("content-length")
                access_status = self._classify_response(response)
                return FetchOutcome(
                    url=url,
                    url_final=str(response.url),
                    status_code=response.status_code,
                    content_type=response.headers.get("content-type"),
                    content_disposition=response.headers.get("content-disposition"),
                    content_length=int(content_length) if content_length and content_length.isdigit() else None,
                    initial_bytes=initial_bytes,
                    html_text=None,
                    access_status=access_status,
                    error_message=None,
                    attempts=attempts,
                )
        except httpx.TimeoutException as exc:
            return self._empty_outcome(url, AccessStatus.TIMEOUT, str(exc), attempts)
        except httpx.HTTPError as exc:
            return self._empty_outcome(url, self._error_to_status(exc), str(exc), attempts)

    def fetch_html(self, url: str) -> FetchOutcome:
        """Descarga completa de una pagina HTML (necesaria para extraer enlaces)."""
        domain = self._domain(url)
        if self._throttle.is_paused(domain):
            return self._empty_outcome(url, AccessStatus.UNKNOWN, "dominio pausado por errores previos", 0)

        lock = self._throttle.lock_for(domain)
        with lock:
            return self._fetch_html_locked(url, domain)

    def _fetch_html_locked(self, url: str, domain: str) -> FetchOutcome:
        attempts = 0
        last_exc: Exception | None = None

        while attempts <= self._max_retries:
            attempts += 1
            self._throttle.wait_turn(domain)
            try:
                response = self._client.get(url)

                if response.status_code == 421:
                    retried = self._handle_421(url)
                    if retried is None:
                        self._throttle.record_result(domain, success=False)
                        return self._empty_outcome(url, AccessStatus.MISDIRECTED, "HTTP 421 persistente", attempts)
                    response = retried

                access_status = self._classify_response(response)
                success = access_status in (AccessStatus.AVAILABLE, AccessStatus.REDIRECTED)
                self._throttle.record_result(domain, success=success)

                if not success and response.status_code in _RETRYABLE_STATUS and attempts <= self._max_retries:
                    continue

                content_type = response.headers.get("content-type", "")
                is_html = "html" in content_type.lower() or content_type == ""
                html_text = response.text if is_html and success else None

                return FetchOutcome(
                    url=url,
                    url_final=str(response.url),
                    status_code=response.status_code,
                    content_type=response.headers.get("content-type"),
                    content_disposition=response.headers.get("content-disposition"),
                    content_length=len(response.content) if response.content else None,
                    initial_bytes=response.content[: self._max_probe_bytes],
                    html_text=html_text,
                    access_status=access_status,
                    error_message=None,
                    attempts=attempts,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                self._throttle.record_result(domain, success=False)
            except httpx.HTTPError as exc:
                last_exc = exc
                self._throttle.record_result(domain, success=False)

        return self._empty_outcome(
            url,
            self._error_to_status(last_exc),
            str(last_exc) if last_exc else "error desconocido",
            attempts,
        )

    @staticmethod
    def _error_to_status(exc: Exception | None) -> AccessStatus:
        if isinstance(exc, httpx.TimeoutException):
            return AccessStatus.TIMEOUT
        if isinstance(exc, httpx.ConnectError):
            return AccessStatus.SERVER_ERROR
        if exc is not None and "ssl" in type(exc).__name__.lower():
            return AccessStatus.SSL_ERROR
        return AccessStatus.UNKNOWN
