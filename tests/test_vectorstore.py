"""Tests de la logica de indexado (idempotencia, ids de chunk) sin cargar un
modelo de embeddings real: se sustituye Chroma/embeddings por dobles simples,
igual que test_tools.py hace con el retriever."""

from __future__ import annotations

from pathlib import Path

from langchain_core.documents import Document

from uis_agent import vectorstore as vs_mod
from uis_agent.ingest import CatalogDocument
from uis_agent.settings import AgentSettings


class _FakeVectorstore:
    def __init__(self):
        self.added: list[tuple[list[Document], list[str]]] = []
        self.deleted: list[list[str]] = []

    def add_documents(self, docs, ids):
        self.added.append((docs, ids))

    def delete(self, ids):
        self.deleted.append(ids)


def test_chunk_ids_son_estables_y_unicos_por_pagina():
    chunks = [
        Document(page_content="a", metadata={"pagina": 1}),
        Document(page_content="b", metadata={"pagina": 1}),
        Document(page_content="c", metadata={"pagina": 2}),
    ]
    ids = vs_mod._chunk_ids("res-1", chunks)
    assert ids == ["res-1:1:0", "res-1:1:1", "res-1:2:0"]
    assert len(set(ids)) == len(ids)


def _fake_catalog_doc(resource_id: str) -> CatalogDocument:
    return CatalogDocument(
        resource_id=resource_id,
        path=Path(f"/tmp/{resource_id}.pdf"),
        metadata={"titulo": resource_id},
    )


def test_index_catalog_es_idempotente(monkeypatch, tmp_path):
    settings = AgentSettings(vectorstore_dir=tmp_path / "vectorstore")
    docs = [_fake_catalog_doc("res-1"), _fake_catalog_doc("res-2")]

    fake_store = _FakeVectorstore()
    monkeypatch.setattr(vs_mod, "resolve_catalog_documents", lambda _engine, _settings: docs)
    monkeypatch.setattr(vs_mod, "get_vectorstore", lambda _settings: fake_store)
    monkeypatch.setattr(
        vs_mod,
        "_chunks_for",
        lambda catalog_doc, _settings: [Document(page_content="texto", metadata={"pagina": 1})],
    )

    summary_1 = vs_mod.index_catalog(engine=None, settings=settings)
    assert len(summary_1.indexed) == 2
    assert summary_1.total_chunks == 2
    assert len(fake_store.added) == 2

    summary_2 = vs_mod.index_catalog(engine=None, settings=settings)
    assert summary_2.indexed == []
    assert len(summary_2.skipped_already_indexed) == 2
    assert len(fake_store.added) == 2  # no se volvio a agregar nada


def test_index_catalog_force_reindexa_y_borra_chunks_previos(monkeypatch, tmp_path):
    settings = AgentSettings(vectorstore_dir=tmp_path / "vectorstore")
    docs = [_fake_catalog_doc("res-1")]

    fake_store = _FakeVectorstore()
    monkeypatch.setattr(vs_mod, "resolve_catalog_documents", lambda _engine, _settings: docs)
    monkeypatch.setattr(vs_mod, "get_vectorstore", lambda _settings: fake_store)
    monkeypatch.setattr(
        vs_mod,
        "_chunks_for",
        lambda catalog_doc, _settings: [Document(page_content="texto", metadata={"pagina": 1})],
    )

    vs_mod.index_catalog(engine=None, settings=settings)
    summary = vs_mod.index_catalog(engine=None, settings=settings, force=True)

    assert len(summary.indexed) == 1
    assert len(fake_store.deleted) == 1


def test_index_catalog_omite_documentos_sin_texto(monkeypatch, tmp_path):
    settings = AgentSettings(vectorstore_dir=tmp_path / "vectorstore")
    docs = [_fake_catalog_doc("res-1")]

    fake_store = _FakeVectorstore()
    monkeypatch.setattr(vs_mod, "resolve_catalog_documents", lambda _engine, _settings: docs)
    monkeypatch.setattr(vs_mod, "get_vectorstore", lambda _settings: fake_store)
    monkeypatch.setattr(vs_mod, "_chunks_for", lambda catalog_doc, _settings: [])

    summary = vs_mod.index_catalog(engine=None, settings=settings)
    assert summary.indexed == []
    assert summary.skipped_no_text == ["res-1"]
