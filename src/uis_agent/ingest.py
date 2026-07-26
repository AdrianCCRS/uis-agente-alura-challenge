"""Extraccion, limpieza y fragmentacion de los documentos descargados en Fase 0.

Pipeline por documento:

1. Localizar el archivo en `data/downloads/` a traves de `manifest.json`
   (generado por `uis_catalog.downloader`) y resolver sus metadatos del
   catalogo (categoria, tipo_documento, anio, organismo_emisor, url, titulo)
   via `uis_catalog.database`.
2. Extraer texto pagina por pagina con `pypdf`. Cuando una pagina no tiene
   texto nativo suficiente (diagnostico: ~74% de los PDFs descargados son
   escaneos), se hace OCR de esa pagina especifica con Tesseract
   (`pdf2image` + `pytesseract`, idioma configurable).
3. Limpiar el texto (normalizar espacios en blanco) y fragmentarlo con
   `RecursiveCharacterTextSplitter`, respetando limites de pagina: cada
   fragmento queda asociado a una unica pagina y su origen (`nativo`/`ocr`).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import Engine

from uis_agent.manifest import load_manifest
from uis_agent.settings import AgentSettings

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


class IngestError(Exception):
    """No se pudo abrir o leer un documento (ej. cifrado sin contrasena conocida)."""


@dataclass
class PageText:
    page_number: int
    text: str
    origin: str  # "nativo" | "ocr"


def clean_text(text: str) -> str:
    text = _WHITESPACE_RE.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def extract_pdf_pages(
    path: Path,
    *,
    ocr_language: str = "spa",
    ocr_min_chars: int = 20,
) -> list[PageText]:
    """Extrae el texto de cada pagina, con fallback a OCR pagina por pagina."""
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            reader.decrypt("")
    except (PdfReadError, NotImplementedError, ValueError, OSError) as exc:
        raise IngestError(f"No se pudo abrir {path}: {exc}") from exc

    pages: list[PageText] = []

    for index, page in enumerate(reader.pages):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as exc:  # noqa: BLE001 - pypdf puede lanzar variados errores por PDF corrupto
            logger.warning("Fallo extraccion nativa en %s pagina %d: %s", path, index + 1, exc)
            text = ""

        origin = "nativo"
        if len(text) < ocr_min_chars:
            # Se renderiza SOLO esta pagina (no el PDF completo): documentos
            # de cientos de paginas escaneadas agotaban la memoria si se
            # rasterizaban todas a la vez con convert_from_path sin limites.
            image = _render_single_page_for_ocr(path, page_number=index + 1)
            if image is not None:
                text = _ocr_page(image, language=ocr_language)
                origin = "ocr"

        pages.append(PageText(page_number=index + 1, text=clean_text(text), origin=origin))

    return pages


def _render_single_page_for_ocr(path: Path, *, page_number: int):  # -> PIL.Image.Image | None
    from pdf2image import convert_from_path

    images = convert_from_path(str(path), dpi=200, first_page=page_number, last_page=page_number)
    return images[0] if images else None


def _ocr_page(image, *, language: str) -> str:
    import pytesseract

    return pytesseract.image_to_string(image, lang=language)


@dataclass
class CatalogDocument:
    resource_id: str
    path: Path
    metadata: dict


def resolve_catalog_documents(engine: Engine, settings: AgentSettings) -> list[CatalogDocument]:
    """Une el manifiesto de descargas con los metadatos del catalogo de Fase 0."""
    from uis_catalog import database

    manifest = load_manifest(settings.manifest_path)
    resource_ids = [entry.resource_id for entry in manifest.values()]
    resources_by_id = {r["id"]: r for r in database.fetch_resources_by_ids(engine, resource_ids)}

    documents: list[CatalogDocument] = []
    for entry in manifest.values():
        resource = resources_by_id.get(entry.resource_id)
        if resource is None:
            logger.warning("Recurso %s (manifest) no encontrado en el catalogo; se omite.", entry.resource_id)
            continue
        path = Path(entry.path)
        if not path.exists():
            logger.warning("Archivo %s listado en el manifiesto no existe en disco; se omite.", path)
            continue
        documents.append(
            CatalogDocument(
                resource_id=entry.resource_id,
                path=path,
                metadata={
                    "resource_id": entry.resource_id,
                    "titulo": resource.get("titulo") or path.name,
                    "categoria": resource.get("categoria"),
                    "subcategoria": resource.get("subcategoria"),
                    "tipo_documento": resource.get("tipo_documento"),
                    "numero_documento": resource.get("numero_documento"),
                    "anio": resource.get("anio"),
                    "organismo_emisor": resource.get("organismo_emisor"),
                    "sede": resource.get("sede"),
                    "url": resource.get("url_final") or resource.get("url"),
                },
            )
        )
    return documents


def build_page_documents(catalog_doc: CatalogDocument, settings: AgentSettings) -> Iterator[Document]:
    try:
        pages = extract_pdf_pages(
            catalog_doc.path,
            ocr_language=settings.ocr_language,
            ocr_min_chars=settings.ocr_min_chars_per_page,
        )
    except IngestError as exc:
        logger.warning("%s", exc)
        return

    for page in pages:
        if not page.text:
            continue
        metadata = {
            **catalog_doc.metadata,
            "pagina": page.page_number,
            "texto_origen": page.origin,
        }
        # Chroma no acepta None como valor de metadata (solo str/int/float/bool).
        metadata = {k: v for k, v in metadata.items() if v is not None}
        yield Document(page_content=page.text, metadata=metadata)


def chunk_documents(page_documents: list[Document], settings: AgentSettings) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    return splitter.split_documents(page_documents)


def iter_chunks_for_catalog(
    engine: Engine, settings: AgentSettings
) -> Iterator[tuple[CatalogDocument, list[Document]]]:
    """Genera, por documento del catalogo, sus fragmentos listos para indexar."""
    for catalog_doc in resolve_catalog_documents(engine, settings):
        page_docs = list(build_page_documents(catalog_doc, settings))
        if not page_docs:
            continue
        yield catalog_doc, chunk_documents(page_docs, settings)
