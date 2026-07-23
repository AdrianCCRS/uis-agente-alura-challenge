"""Extraccion de metadatos por expresiones regulares y palabras clave.

Sin modelos de lenguaje: todo se basa en `config/classification_rules.yaml`.
Cuando un dato no puede determinarse con confianza se deja en `None` y se
marca `requiere_revision_manual = True` en el resultado.
"""

from __future__ import annotations

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import yaml

from uis_catalog.models import ExtractedMetadata, ResourceCategory
from uis_catalog.normalizer import strip_accents

_SPANISH_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

_FULL_DATE_PATTERN = re.compile(
    r"\b(\d{1,2})\s+de\s+("
    + "|".join(_SPANISH_MONTHS)
    + r")\s+de\s+(\d{4})\b"
)


def _detect_full_date(haystack: str) -> datetime | None:
    m = _FULL_DATE_PATTERN.search(haystack)
    if not m:
        return None
    day, month_name, year = m.groups()
    month = _SPANISH_MONTHS[month_name]
    try:
        return datetime(int(year), month, int(day))
    except ValueError:
        return None


@lru_cache
def load_rules(path: Path | str) -> dict:
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _matches_any(haystack: str, keywords: list[str]) -> bool:
    return any(strip_accents(kw) in haystack for kw in keywords)


def _detect_document_type(haystack: str, rules: dict) -> tuple[str | None, ResourceCategory]:
    for _key, spec in (rules.get("document_types") or {}).items():
        if _matches_any(haystack, spec.get("keywords", [])):
            category = ResourceCategory(spec.get("category", "otro"))
            return spec.get("label"), category
    return None, ResourceCategory.OTRO


def _detect_act_number_and_year(haystack: str, rules: dict) -> tuple[str | None, int | None]:
    for pattern in rules.get("act_number_patterns", []):
        m = re.search(pattern, haystack, flags=re.IGNORECASE)
        if m:
            groups = m.groups()
            number = groups[0] if groups else None
            year = int(groups[1]) if len(groups) > 1 and groups[1] else None
            if year is None:
                year_pattern = rules.get("year_pattern")
                if year_pattern:
                    ym = re.search(year_pattern, haystack)
                    if ym:
                        year = int(ym.group(0))
            return number, year

    year = None
    year_pattern = rules.get("year_pattern")
    if year_pattern:
        ym = re.search(year_pattern, haystack)
        if ym:
            year = int(ym.group(0))
    return None, year


def _detect_from_list(haystack: str, entries: list[dict]) -> str | None:
    for entry in entries:
        if _matches_any(haystack, entry.get("keywords", [])):
            return entry.get("label")
    return None


def extract_metadata(text: str, rules_path: Path | str) -> ExtractedMetadata:
    """Extrae metadatos a partir de un texto (titulo + fragmento de URL).

    `text` debe combinar el titulo del enlace y, cuando sea util, la propia
    URL decodificada, ya que muchos documentos solo llevan el numero de acto
    en el nombre del archivo.
    """
    rules = load_rules(rules_path)
    haystack = strip_accents(text or "")

    tipo_documento, categoria = _detect_document_type(haystack, rules)
    numero_documento, anio = _detect_act_number_and_year(haystack, rules)
    fecha_documento = _detect_full_date(haystack)
    if fecha_documento is not None:
        anio = fecha_documento.year
    organismo_emisor = _detect_from_list(haystack, rules.get("issuing_bodies", []))
    sede = _detect_from_list(haystack, rules.get("sedes", []))
    poblacion = _detect_from_list(haystack, rules.get("poblaciones", []))

    requiere_revision = tipo_documento is None or (categoria == ResourceCategory.OTRO)

    return ExtractedMetadata(
        tipo_documento=tipo_documento,
        numero_documento=numero_documento,
        anio=anio,
        fecha_documento=fecha_documento,
        organismo_emisor=organismo_emisor,
        sede=sede,
        poblacion=poblacion,
        categoria=categoria,
        subcategoria=None,
        requiere_revision_manual=requiere_revision,
    )
