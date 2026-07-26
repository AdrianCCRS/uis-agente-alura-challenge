"""Lectura del manifiesto de descargas generado por `uis_catalog.downloader`.

El manifiesto (`data/downloads/manifest.json`) es la union entre los archivos
ya descargados en disco y sus `resource_id` en el catalogo SQLite de Fase 0.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ManifestEntry:
    sha256: str
    resource_id: str
    url: str
    path: str
    size_bytes: int | None
    downloaded_at: str | None


def load_manifest(path: Path) -> dict[str, ManifestEntry]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return {
        sha256: ManifestEntry(
            sha256=sha256,
            resource_id=entry["resource_id"],
            url=entry["url"],
            path=entry["path"],
            size_bytes=entry.get("size_bytes"),
            downloaded_at=entry.get("downloaded_at"),
        )
        for sha256, entry in raw.items()
    }
