"""Manejo de robots.txt con cache por dominio.

Se descarga robots.txt una sola vez por dominio y por ejecucion. Si no se
puede obtener (error de red, 404, etc.) se asume permitido por defecto,
que es el comportamiento estandar cuando robots.txt no existe.
"""

from __future__ import annotations

import logging
import urllib.robotparser
from urllib.parse import urlsplit

import httpx

logger = logging.getLogger(__name__)


class RobotsCache:
    def __init__(self, *, user_agent: str, timeout: float = 10.0, enabled: bool = True) -> None:
        self._user_agent = user_agent
        self._timeout = timeout
        self._enabled = enabled
        self._parsers: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _robots_url(self, url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}/robots.txt"

    def _get_parser(self, url: str) -> urllib.robotparser.RobotFileParser:
        parts = urlsplit(url)
        key = f"{parts.scheme}://{parts.netloc}"
        if key in self._parsers:
            return self._parsers[key]

        parser = urllib.robotparser.RobotFileParser()
        robots_url = self._robots_url(url)
        try:
            with httpx.Client(http1=True, http2=False, timeout=self._timeout, follow_redirects=True) as client:
                response = client.get(robots_url, headers={"User-Agent": self._user_agent})
            if response.status_code == 200:
                parser.parse(response.text.splitlines())
            else:
                # Sin robots.txt (404 u otro codigo) -> todo permitido.
                parser.parse([])
        except httpx.HTTPError as exc:
            logger.warning("No se pudo obtener robots.txt de %s: %s", robots_url, exc)
            parser.parse([])

        self._parsers[key] = parser
        return parser

    def can_fetch(self, url: str) -> bool:
        if not self._enabled:
            return True
        try:
            parser = self._get_parser(url)
            return parser.can_fetch(self._user_agent, url)
        except Exception:  # noqa: BLE001 - robots.txt malformado no debe romper el rastreo
            logger.warning("robots.txt invalido para %s, se asume permitido", url)
            return True
