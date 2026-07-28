"""Tests de las tools del agente contra un catalogo SQLite en memoria.

El vectorstore/retriever se sustituye por un doble simple: estas tools no
deben depender de un modelo de embeddings real para probarse (mismo
espiritu que respx en Fase 0: aislar la logica propia de la infraestructura
externa/pesada).
"""

from __future__ import annotations

from sqlalchemy import create_engine

from uis_catalog import database
from uis_catalog.models import AccessStatus, Priority, Resource, ResourceCategory


class _FakeDocument:
    def __init__(self, page_content: str, metadata: dict):
        self.page_content = page_content
        self.metadata = metadata


class _FakeVectorstore:
    def __init__(self, docs_with_scores: list[tuple]):
        self._docs_with_scores = docs_with_scores

    def similarity_search_with_score(self, _query: str, k: int) -> list[tuple]:
        return self._docs_with_scores[:k]


def _resource(**overrides) -> Resource:
    base = dict(
        id="r" * 64,
        titulo="Acuerdo 123 de 2024",
        url="https://uis.edu.co/acuerdo123.pdf",
        url_normalizada="https://uis.edu.co/acuerdo123.pdf",
        dominio="uis.edu.co",
        tipo_recurso="pdf",
        categoria=ResourceCategory.ACUERDO,
        prioridad=Priority.HIGH,
        estado_acceso=AccessStatus.AVAILABLE,
        codigo_http=200,
        anio=2024,
        organismo_emisor="Consejo Academico",
    )
    base.update(overrides)
    return Resource(**base)


def _build_tools_with_fake_vectorstore(monkeypatch, docs_with_scores: list[tuple] | None = None):
    from uis_agent import tools as tools_mod
    from uis_agent.settings import AgentSettings

    engine = create_engine("sqlite:///:memory:", future=True)
    database.init_db(engine)
    database.upsert_resource(engine, _resource())
    database.upsert_resource(engine, _resource(id="s" * 64, anio=2023, organismo_emisor="Consejo Superior"))

    monkeypatch.setattr("uis_catalog.database.get_engine", lambda _url: engine)
    monkeypatch.setattr(
        tools_mod, "get_vectorstore", lambda _settings: _FakeVectorstore(docs_with_scores or [])
    )

    settings = AgentSettings(catalog_database_url="sqlite:///:memory:")
    tracker = tools_mod.RetrievalTracker()
    tools = tools_mod.build_tools(settings, tracker)
    return tools, tracker


def test_buscar_en_documentos_sin_resultados(monkeypatch):
    tools, tracker = _build_tools_with_fake_vectorstore(monkeypatch, docs_with_scores=[])
    buscar = next(t for t in tools if t.name == "buscar_en_documentos")
    resultado = buscar.invoke({"consulta": "algo"})
    assert "No se encontraron fragmentos" in resultado
    assert tracker.chunks == []


def test_buscar_en_documentos_incluye_fuente_y_contenido(monkeypatch):
    doc = _FakeDocument(
        "El plazo para radicar es de 10 dias habiles.",
        {
            "titulo": "Reglamento X",
            "categoria": "reglamento",
            "anio": 2024,
            "pagina": 3,
            "texto_origen": "nativo",
            "url": "https://uis.edu.co/x.pdf",
        },
    )
    tools, tracker = _build_tools_with_fake_vectorstore(monkeypatch, docs_with_scores=[(doc, 6.0)])
    buscar = next(t for t in tools if t.name == "buscar_en_documentos")
    resultado = buscar.invoke({"consulta": "plazo"})
    assert "Reglamento X" in resultado
    assert "plazo para radicar" in resultado
    assert tracker.chunks == [(doc, 6.0)]


def test_buscar_en_documentos_filtra_por_distancia_maxima(monkeypatch):
    """Fragmentos por encima del umbral de distancia (fuera de dominio) se
    descartan: la tool debe devolver el aviso de sin evidencia, no texto
    irrelevante, y no debe registrarlos en el tracker."""
    doc_lejano = _FakeDocument(
        "Texto sin relacion con la consulta.",
        {"titulo": "Documento irrelevante", "categoria": "otro", "pagina": 1, "url": "https://uis.edu.co/z.pdf"},
    )
    tools, tracker = _build_tools_with_fake_vectorstore(monkeypatch, docs_with_scores=[(doc_lejano, 25.0)])
    buscar = next(t for t in tools if t.name == "buscar_en_documentos")
    resultado = buscar.invoke({"consulta": "quien fue Simon Bolivar"})
    assert "No se encontraron fragmentos suficientemente relevantes" in resultado
    assert tracker.chunks == []


def test_contar_recursos_sin_filtros(monkeypatch):
    tools, _tracker = _build_tools_with_fake_vectorstore(monkeypatch)
    contar = next(t for t in tools if t.name == "contar_recursos")
    resultado = contar.invoke({})
    assert "Total de recursos" in resultado
    assert "2" in resultado


def test_contar_recursos_filtra_por_anio(monkeypatch):
    tools, _tracker = _build_tools_with_fake_vectorstore(monkeypatch)
    contar = next(t for t in tools if t.name == "contar_recursos")
    resultado = contar.invoke({"anio": 2024})
    assert resultado.strip().endswith("1")


def test_listar_organismos_emisores(monkeypatch):
    tools, _tracker = _build_tools_with_fake_vectorstore(monkeypatch)
    listar = next(t for t in tools if t.name == "listar_organismos_emisores")
    resultado = listar.invoke({})
    assert "Consejo Academico" in resultado
    assert "Consejo Superior" in resultado
