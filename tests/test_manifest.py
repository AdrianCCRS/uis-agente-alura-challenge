import json
from pathlib import Path

from uis_agent.manifest import load_manifest


def test_load_manifest_inexistente_devuelve_vacio(tmp_path: Path):
    assert load_manifest(tmp_path / "no-existe.json") == {}


def test_load_manifest_parsea_entradas(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "abc123": {
                    "resource_id": "res-1",
                    "url": "https://uis.edu.co/doc.pdf",
                    "path": "data/downloads/acuerdo/2024/abc123_doc.pdf",
                    "size_bytes": 1000,
                    "downloaded_at": "2026-01-01T00:00:00Z",
                }
            }
        ),
        encoding="utf-8",
    )

    entries = load_manifest(manifest_path)
    assert len(entries) == 1
    entry = entries["abc123"]
    assert entry.resource_id == "res-1"
    assert entry.path == "data/downloads/acuerdo/2024/abc123_doc.pdf"
    assert entry.size_bytes == 1000
