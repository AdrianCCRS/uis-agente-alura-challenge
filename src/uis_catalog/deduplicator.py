"""Deteccion de posibles duplicados (varios niveles, sin borrar nada).

Nivel 1 (URL normalizada identica) ya lo resuelve `normalizer.resource_id`:
dos URLs que normalizan igual comparten `id` y se fusionan via UPSERT, por
lo que no generan una fila en `duplicate_candidates`. Este modulo cubre los
niveles 2 a 5 (comparando contra recursos ya existentes en el catalogo).
El nivel 6 (hash de contenido) se aplica en `downloader.py`, que es el unico
lugar donde se descarga el contenido completo de un archivo.

Ningun duplicado se elimina automaticamente: se registra la relacion y se
marca `posible_duplicado = True` en el recurso nuevo.
"""

from __future__ import annotations

from uis_catalog.models import DuplicateCandidate, Resource
from uis_catalog.normalizer import normalize_title, strip_accents


def _normalized_title(title: str | None) -> str | None:
    title = normalize_title(title)
    return strip_accents(title) if title else None


def find_duplicate_candidates(candidate: Resource, existing: list[dict]) -> list[DuplicateCandidate]:
    """Compara `candidate` contra recursos ya catalogados (excluyendo el mismo id)."""
    matches: list[DuplicateCandidate] = []
    others = [r for r in existing if r["id"] != candidate.id]

    if candidate.url_final:
        for other in others:
            if other.get("url_final") and other["url_final"] == candidate.url_final:
                matches.append(
                    DuplicateCandidate(
                        resource_id=candidate.id,
                        duplicate_of_resource_id=other["id"],
                        nivel="url_final",
                        detalle=candidate.url_final,
                    )
                )
                break

    if candidate.nombre_archivo:
        for other in others:
            if other.get("nombre_archivo") and other["nombre_archivo"] == candidate.nombre_archivo:
                matches.append(
                    DuplicateCandidate(
                        resource_id=candidate.id,
                        duplicate_of_resource_id=other["id"],
                        nivel="nombre_archivo",
                        detalle=candidate.nombre_archivo,
                    )
                )
                break

    candidate_title = _normalized_title(candidate.titulo)
    if candidate_title:
        for other in others:
            if _normalized_title(other.get("titulo")) == candidate_title:
                matches.append(
                    DuplicateCandidate(
                        resource_id=candidate.id,
                        duplicate_of_resource_id=other["id"],
                        nivel="titulo",
                        detalle=candidate_title,
                    )
                )
                break

    if candidate.tipo_documento and candidate.numero_documento and candidate.anio:
        for other in others:
            if (
                other.get("tipo_documento") == candidate.tipo_documento
                and other.get("numero_documento") == candidate.numero_documento
                and other.get("anio") == candidate.anio
            ):
                matches.append(
                    DuplicateCandidate(
                        resource_id=candidate.id,
                        duplicate_of_resource_id=other["id"],
                        nivel="acto_administrativo",
                        detalle=f"{candidate.tipo_documento} {candidate.numero_documento}/{candidate.anio}",
                    )
                )
                break

    return matches
