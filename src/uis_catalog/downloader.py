"""Descarga selectiva de documentos ya catalogados.

Este modulo NUNCA se ejecuta automaticamente durante `crawl`. Solo se activa
via el comando `download`, y solo descarga lo que el usuario pida
explicitamente (por prioridad, categoria, ids o tamano maximo).

Los archivos se guardan en `data/downloads/<categoria>/<anio>/` con nombres
seguros, y se registra un manifiesto (`manifest.json`) con el SHA-256 de
cada archivo. Un archivo con un hash ya presente en el manifiesto no se
vuelve a descargar.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import Engine

from uis_catalog import database

logger = logging.getLogger(__name__)

_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_NON_DOWNLOADABLE_TYPES = {"html", "other"}


@dataclass
class DownloadResult:
    resource_id: str
    url: str
    status: str  # downloaded | skipped_duplicate_hash | skipped_too_large | skipped_error | skipped_type
    path: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    error: str | None = None


@dataclass
class DownloadSummary:
    results: list[DownloadResult] = field(default_factory=list)

    @property
    def downloaded(self) -> int:
        return sum(1 for r in self.results if r.status == "downloaded")

    @property
    def skipped(self) -> int:
        return sum(1 for r in self.results if r.status != "downloaded")


def _safe_filename(resource: dict) -> str:
    base: str = resource.get("nombre_archivo") or resource.get("id") or resource["id"]
    base = _UNSAFE_CHARS.sub("_", base)[:150]
    if not base:
        base = resource["id"]
    return f"{resource['id'][:10]}_{base}"


def _load_manifest(manifest_path: Path) -> dict:
    if manifest_path.exists():
        with manifest_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _save_manifest(manifest_path: Path, manifest: dict) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2, default=str)


def select_resources(
    engine: Engine,
    *,
    priority: str | None = None,
    category: str | None = None,
    ids: list[str] | None = None,
    max_size_mb: float | None = None,
) -> list[dict]:
    if ids:
        resources = _resolve_ids(engine, ids)
    elif priority:
        resources = database.fetch_resources_by_priority(engine, priority)
    elif category:
        resources = database.fetch_resources_by_category(engine, category)
    else:
        resources = database.fetch_all_resources(engine)

    if not ids:
        resources = [r for r in resources if r.get("tipo_recurso") not in _NON_DOWNLOADABLE_TYPES]

    if max_size_mb is not None:
        max_bytes = int(max_size_mb * 1024 * 1024)
        resources = [r for r in resources if r.get("tamano_bytes") is None or r["tamano_bytes"] <= max_bytes]

    return resources


def _resolve_ids(engine: Engine, ids: list[str]) -> list[dict]:
    all_resources = database.fetch_all_resources(engine)
    by_exact = {r["id"]: r for r in all_resources}
    resolved: list[dict] = []
    for wanted in ids:
        if wanted in by_exact:
            resolved.append(by_exact[wanted])
            continue
        prefix_matches = [r for r in all_resources if r["id"].startswith(wanted)]
        if len(prefix_matches) == 1:
            resolved.append(prefix_matches[0])
        elif len(prefix_matches) > 1:
            logger.warning("El id/prefijo '%s' es ambiguo (%d coincidencias); se omite.", wanted, len(prefix_matches))
        else:
            logger.warning("No se encontro ningun recurso con id/prefijo '%s'.", wanted)
    return resolved


def download_selected(
    engine: Engine,
    *,
    downloads_dir: Path,
    user_agent: str,
    timeout: float,
    delay_seconds: float,
    priority: str | None = None,
    category: str | None = None,
    ids: list[str] | None = None,
    max_size_mb: float | None = None,
) -> DownloadSummary:
    resources = select_resources(engine, priority=priority, category=category, ids=ids, max_size_mb=max_size_mb)
    manifest_path = downloads_dir / "manifest.json"
    manifest = _load_manifest(manifest_path)

    summary = DownloadSummary()
    max_bytes = int(max_size_mb * 1024 * 1024) if max_size_mb is not None else None

    with httpx.Client(
        http1=True, http2=False, timeout=timeout, follow_redirects=True, headers={"User-Agent": user_agent}
    ) as client:
        for idx, resource in enumerate(resources):
            if idx > 0:
                time.sleep(delay_seconds)
            result = _download_one(client, resource, downloads_dir, manifest, max_bytes=max_bytes)
            summary.results.append(result)
            if result.status == "downloaded" and result.sha256:
                manifest[result.sha256] = {
                    "resource_id": result.resource_id,
                    "url": result.url,
                    "path": result.path,
                    "size_bytes": result.size_bytes,
                    "downloaded_at": datetime.now(UTC).isoformat(),
                }
                _save_manifest(manifest_path, manifest)

    return summary


def _download_one(
    client: httpx.Client, resource: dict, downloads_dir: Path, manifest: dict, *, max_bytes: int | None
) -> DownloadResult:
    url = resource.get("url_final") or resource["url"]
    resource_id = resource["id"]

    if resource.get("tipo_recurso") in _NON_DOWNLOADABLE_TYPES:
        return DownloadResult(resource_id=resource_id, url=url, status="skipped_type")

    category = resource.get("categoria") or "otro"
    year = str(resource.get("anio") or "sin_anio")
    dest_dir = downloads_dir / category / year
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / _safe_filename(resource)

    try:
        hasher = hashlib.sha256()
        total = 0
        tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
        with client.stream("GET", url) as response:
            if response.status_code >= 400:
                return DownloadResult(
                    resource_id=resource_id, url=url, status="skipped_error", error=f"HTTP {response.status_code}"
                )
            with tmp_path.open("wb") as fh:
                for chunk in response.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if max_bytes is not None and total > max_bytes:
                        fh.close()
                        tmp_path.unlink(missing_ok=True)
                        return DownloadResult(resource_id=resource_id, url=url, status="skipped_too_large")
                    hasher.update(chunk)
                    fh.write(chunk)

        digest = hasher.hexdigest()
        if digest in manifest:
            tmp_path.unlink(missing_ok=True)
            return DownloadResult(
                resource_id=resource_id,
                url=url,
                status="skipped_duplicate_hash",
                sha256=digest,
                path=manifest[digest].get("path"),
                size_bytes=total,
            )

        tmp_path.replace(dest_path)
        return DownloadResult(
            resource_id=resource_id,
            url=url,
            status="downloaded",
            path=str(dest_path),
            sha256=digest,
            size_bytes=total,
        )
    except httpx.HTTPError as exc:
        return DownloadResult(resource_id=resource_id, url=url, status="skipped_error", error=str(exc))
