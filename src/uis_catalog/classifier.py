"""Clasificacion de tipo de recurso y prioridad preliminar.

El tipo de recurso NUNCA se decide solo por la extension de la URL: se
combinan (en orden de confianza) la firma binaria inicial (si se descargo
una muestra), el encabezado Content-Type, el nombre sugerido por
Content-Disposition y, por ultimo, la extension de la URL final.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlsplit

from uis_catalog.models import Priority, ResourceCategory
from uis_catalog.normalizer import strip_accents

_EXTENSION_MAP: dict[str, str] = {
    ".html": "html",
    ".htm": "html",
    ".pdf": "pdf",
    ".doc": "doc",
    ".docx": "docx",
    ".xls": "xls",
    ".xlsx": "xlsx",
    ".csv": "csv",
    ".txt": "txt",
    ".zip": "zip",
}

_CONTENT_TYPE_MAP: dict[str, str] = {
    "text/html": "html",
    "application/xhtml+xml": "html",
    "application/pdf": "pdf",
    "application/msword": "doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.ms-excel": "xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/csv": "csv",
    "text/plain": "txt",
    "application/zip": "zip",
    "application/x-zip-compressed": "zip",
}

# Firmas binarias (magic numbers) de los primeros bytes del archivo.
_SIGNATURES: list[tuple[bytes, str]] = [
    (b"%PDF-", "pdf"),
    (b"PK\x03\x04", "zip_family"),  # docx/xlsx/zip comparten firma ZIP
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole_family"),  # doc/xls antiguos (OLE2)
]


def _extension_of(url: str) -> str | None:
    path = urlsplit(url).path
    suffix = Path(unquote(path)).suffix.lower()
    return suffix or None


def guess_resource_type(
    *,
    url_final: str,
    content_type: str | None = None,
    content_disposition: str | None = None,
    initial_bytes: bytes | None = None,
) -> str:
    """Devuelve el valor string de ResourceType mas probable.

    Prioridad: firma binaria > content-type > content-disposition > extension URL.
    """
    if initial_bytes:
        for signature, kind in _SIGNATURES:
            if initial_bytes.startswith(signature):
                if kind in ("pdf",):
                    return "pdf"
                if kind == "zip_family":
                    # Sin mas informacion, un ZIP OOXML puede ser docx/xlsx/zip.
                    # Se deja que content-type/extension decidan el subtipo.
                    break
                if kind == "ole_family":
                    break

    if content_type:
        main_type = content_type.split(";")[0].strip().lower()
        if main_type in _CONTENT_TYPE_MAP:
            return _CONTENT_TYPE_MAP[main_type]

    candidate_names = []
    if content_disposition:
        candidate_names.append(content_disposition)
    candidate_names.append(url_final)

    for name in candidate_names:
        ext = _extension_from_name(name)
        if ext and ext in _EXTENSION_MAP:
            return _EXTENSION_MAP[ext]

    return "other"


def _extension_from_name(name: str) -> str | None:
    if "filename=" in name.lower():
        part = name.split("=", 1)[1].strip().strip('"; ')
        return Path(part).suffix.lower() or None
    return _extension_of(name)


def assign_priority(*, categoria: ResourceCategory, titulo: str | None, url: str, rules: dict) -> Priority:
    """Prioridad automatica preliminar. Puede modificarse manualmente despues."""
    haystack = strip_accents(f"{categoria.value} {titulo or ''} {url}")
    priority_rules = rules.get("priority_rules", {})

    for level in ("high", "medium", "low"):
        keywords = priority_rules.get(level, [])
        if any(strip_accents(kw) in haystack for kw in keywords):
            return Priority(level)

    default = priority_rules.get("default", "medium")
    return Priority(default)
