"""Construccion y carga de la base vectorial (Chroma) sobre los documentos catalogados.

Los embeddings se generan siempre localmente (`sentence-transformers` via
`langchain-huggingface`), sin API key ni llamadas de red — independiente de
que proveedor genere las respuestas de chat (ver `llm.py`). Esto es
deliberado: cambiar `LLM_PROVIDER` nunca debe requerir reindexar ni volver
a pagar/recalcular embeddings.

Idempotente: cada documento indexado se registra en
`data/vectorstore/indexed_state.json` (resource_id -> num_chunks); volver a
correr `index` no reprocesa (ni vuelve a calcular embeddings de) documentos
ya indexados, salvo que se pida `force=True`.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from sqlalchemy import Engine

from uis_agent.ingest import CatalogDocument, build_page_documents, chunk_documents, resolve_catalog_documents
from uis_agent.settings import AgentSettings

logger = logging.getLogger(__name__)

_COLLECTION_NAME = "uis_documentos"


def get_embeddings(settings: AgentSettings) -> HuggingFaceEmbeddings:
    """Modelo de embeddings local (sentence-transformers). Sin API key."""
    return HuggingFaceEmbeddings(model_name=settings.embedding_model)


def get_vectorstore(settings: AgentSettings) -> Chroma:
    settings.ensure_dirs()
    return Chroma(
        collection_name=_COLLECTION_NAME,
        embedding_function=get_embeddings(settings),
        persist_directory=str(settings.vectorstore_dir),
    )


def _state_path(settings: AgentSettings) -> Path:
    return settings.vectorstore_dir / "indexed_state.json"


def _load_state(settings: AgentSettings) -> dict[str, dict]:
    path = _state_path(settings)
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _save_state(settings: AgentSettings, state: dict[str, dict]) -> None:
    path = _state_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)


def _chunk_ids(resource_id: str, chunks: list[Document]) -> list[str]:
    counters: dict[int, int] = {}
    ids = []
    for chunk in chunks:
        page = chunk.metadata.get("pagina", 0)
        n = counters.get(page, 0)
        counters[page] = n + 1
        ids.append(f"{resource_id}:{page}:{n}")
    return ids


@dataclass
class IndexSummary:
    indexed: list[str] = field(default_factory=list)
    skipped_already_indexed: list[str] = field(default_factory=list)
    skipped_no_text: list[str] = field(default_factory=list)
    total_chunks: int = 0


def index_catalog(
    engine: Engine,
    settings: AgentSettings,
    *,
    category: str | None = None,
    resource_ids: set[str] | None = None,
    force: bool = False,
) -> IndexSummary:
    documents = resolve_catalog_documents(engine, settings)
    if category:
        documents = [d for d in documents if d.metadata.get("categoria") == category]
    if resource_ids:
        documents = [d for d in documents if d.resource_id in resource_ids]

    state = _load_state(settings)
    vectorstore = get_vectorstore(settings)
    summary = IndexSummary()

    for catalog_doc in documents:
        if not force and catalog_doc.resource_id in state:
            summary.skipped_already_indexed.append(catalog_doc.resource_id)
            continue

        chunks = _chunks_for(catalog_doc, settings)
        if not chunks:
            summary.skipped_no_text.append(catalog_doc.resource_id)
            continue

        if force and catalog_doc.resource_id in state:
            vectorstore.delete(ids=state[catalog_doc.resource_id].get("chunk_ids", []))

        ids = _chunk_ids(catalog_doc.resource_id, chunks)
        vectorstore.add_documents(chunks, ids=ids)

        state[catalog_doc.resource_id] = {"num_chunks": len(chunks), "chunk_ids": ids}
        _save_state(settings, state)

        summary.indexed.append(catalog_doc.resource_id)
        summary.total_chunks += len(chunks)
        logger.info("Indexado %s (%d fragmentos)", catalog_doc.path.name, len(chunks))

    return summary


def _chunks_for(catalog_doc: CatalogDocument, settings: AgentSettings) -> list[Document]:
    page_docs = list(build_page_documents(catalog_doc, settings))
    if not page_docs:
        return []
    return chunk_documents(page_docs, settings)
