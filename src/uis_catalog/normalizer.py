"""Normalizacion de URLs y utilidades de texto compartidas.

La normalizacion de URL es la base de la deduplicacion de nivel 1: dos URLs
que difieren solo en mayusculas de host, orden de parametros de consulta,
parametros de tracking (utm_*), fragmento (#...) o barra final deben
producir la misma `url_normalizada` y por lo tanto el mismo `id` estable.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "ref",
}

_DEFAULT_PORTS = {"http": 80, "https": 443}


def strip_accents(text: str) -> str:
    """Quita tildes/diacriticos, deja el texto en minusculas."""
    normalized = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return without_accents.lower()


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_url(raw_url: str) -> str:
    """Normaliza una URL para deduplicacion y para generar el id estable.

    Reglas aplicadas:
    - esquema y host en minusculas;
    - se elimina el puerto por defecto (80/443);
    - se elimina el fragmento (#...);
    - se eliminan parametros de tracking conocidos (utm_*, fbclid, gclid, ref);
    - los parametros de consulta restantes se ordenan alfabeticamente;
    - se elimina la barra final de la ruta, salvo que la ruta sea "/".
    """
    parts = urlsplit(raw_url.strip())

    scheme = parts.scheme.lower() or "https"
    host = parts.hostname.lower() if parts.hostname else ""
    port = parts.port
    if port and _DEFAULT_PORTS.get(scheme) == port:
        port = None
    netloc = host if port is None else f"{host}:{port}"

    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    if path == "":
        path = "/"

    query_pairs = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in _TRACKING_PARAMS
    ]
    query_pairs.sort(key=lambda kv: (kv[0], kv[1]))
    query = urlencode(query_pairs)

    return urlunsplit((scheme, netloc, path, query, ""))


def resource_id(url_normalizada: str) -> str:
    """Identificador estable derivado de la URL normalizada (SHA-256, hex)."""
    return hashlib.sha256(url_normalizada.encode("utf-8")).hexdigest()


def normalize_title(title: str | None) -> str | None:
    if title is None:
        return None
    cleaned = normalize_whitespace(title)
    return cleaned or None


def domain_of(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host.lower()
