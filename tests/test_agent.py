"""Tests de los guardrails de agent.py: backstop de fundamentacion (evidencia
real u override a rechazo) y construccion deterministica de citas.

`RagAgent._finalize` es la unica pieza bajo prueba (no requiere LLM real):
se instancia con `__new__` y se le asigna manualmente un `RetrievalTracker`
+ `AgentSettings`, igual que si `__init__` hubiera corrido, para probar la
logica de cierre en aislamiento (mismo espiritu que test_tools.py: sin
infraestructura pesada).
"""

from __future__ import annotations

from langchain_core.documents import Document

from uis_agent.agent import _REFUSAL_MESSAGE, RagAgent, _build_citations, _looks_like_refusal, _strip_llm_citations
from uis_agent.settings import AgentSettings
from uis_agent.tools import RetrievalTracker


def _agent_with_tracker(chunks: list[tuple[Document, float]] | None = None, **settings_kwargs) -> RagAgent:
    agent = RagAgent.__new__(RagAgent)
    agent._settings = AgentSettings(**settings_kwargs)
    agent._tracker = RetrievalTracker()
    if chunks:
        agent._tracker.record(chunks)
    return agent


def test_finalize_sin_evidencia_descarta_respuesta_del_llm():
    """Aunque el LLM haya respondido algo (ej. desde su conocimiento general),
    sin fragmentos ni consultas al catalogo se fuerza el rechazo fijo."""
    agent = _agent_with_tracker(chunks=[])
    respuesta = agent._finalize("Simon Bolivar fue un militar y politico venezolano...", pasos=[])
    assert respuesta.respuesta == _REFUSAL_MESSAGE


def test_finalize_sin_evidencia_ni_tool_calls_tambien_se_rechaza():
    """Cubre el caso en que el LLM ni siquiera invoco una herramienta."""
    agent = _agent_with_tracker()
    respuesta = agent._finalize("La capital de Francia es Paris.", pasos=[])
    assert respuesta.respuesta == _REFUSAL_MESSAGE


def test_finalize_con_estadisticas_no_requiere_fragmentos():
    agent = _agent_with_tracker(chunks=[])
    pasos = [{"herramienta": "contar_recursos", "args": {}, "resultado": "Total: 5"}]
    respuesta = agent._finalize("Hay 5 acuerdos del 2024.", pasos=pasos)
    assert respuesta.respuesta == "Hay 5 acuerdos del 2024."


def test_finalize_con_fragmentos_agrega_citas_deterministicas():
    doc = Document(
        page_content="texto",
        metadata={
            "resource_id": "abc",
            "titulo": "Reglamento X",
            "categoria": "reglamento",
            "anio": 2024,
            "pagina": 3,
            "url": "https://uis.edu.co/x.pdf",
        },
    )
    agent = _agent_with_tracker(chunks=[(doc, 7.5)])
    respuesta = agent._finalize("El plazo es de 10 dias.", pasos=[])
    assert "El plazo es de 10 dias." in respuesta.respuesta
    assert "**Fuentes:**" in respuesta.respuesta
    assert "[Reglamento X](https://uis.edu.co/x.pdf)" in respuesta.respuesta


def test_finalize_no_agrega_citas_si_el_llm_se_abstiene():
    """Aunque haya fragmentos (de baja calidad), si el LLM decide que no son
    suficientes no se le fuerzan citas de fragmentos que el mismo descarto."""
    doc = Document(page_content="texto", metadata={"resource_id": "abc", "titulo": "X", "pagina": 1})
    agent = _agent_with_tracker(chunks=[(doc, 7.5)])
    respuesta = agent._finalize("No encontre evidencia suficiente para responder con certeza.", pasos=[])
    assert "Fuentes" not in respuesta.respuesta


def test_looks_like_refusal():
    assert _looks_like_refusal("No encontré evidencia suficiente...")
    assert _looks_like_refusal("Lo siento, no tengo acceso a esa informacion.")
    assert not _looks_like_refusal("El plazo es de 10 dias habiles.")


def test_strip_llm_citations_quita_seccion_de_fuentes():
    texto = "Respuesta real.\n\n**Fuentes:**\n- Algo inventado (url falsa)"
    assert _strip_llm_citations(texto) == "Respuesta real."


def test_strip_llm_citations_sin_fuentes_no_cambia_nada():
    texto = "Respuesta sin seccion de fuentes."
    assert _strip_llm_citations(texto) == texto


def test_build_citations_deduplica_por_recurso_y_pagina():
    doc1 = Document(page_content="a", metadata={"resource_id": "abc", "titulo": "X", "pagina": 1, "url": "https://uis.edu.co/x.pdf"})
    doc2 = Document(page_content="b", metadata={"resource_id": "abc", "titulo": "X", "pagina": 1, "url": "https://uis.edu.co/x.pdf"})
    doc3 = Document(page_content="c", metadata={"resource_id": "abc", "titulo": "X", "pagina": 2, "url": "https://uis.edu.co/x.pdf"})
    citas = _build_citations([(doc1, 6.0), (doc2, 6.5), (doc3, 7.0)], max_fuentes=6)
    assert citas.count("pág. 1") == 1
    assert citas.count("pág. 2") == 1


def test_build_citations_respeta_max_fuentes_y_prioriza_menor_distancia():
    docs = [
        Document(page_content=str(i), metadata={"resource_id": str(i), "titulo": f"Doc{i}", "pagina": 1})
        for i in range(10)
    ]
    # distancias en orden inverso: Doc9 es el mas relevante (distancia menor)
    chunks = [(doc, 10.0 - i) for i, doc in enumerate(docs)]
    citas = _build_citations(chunks, max_fuentes=3)
    assert citas.count("Doc") == 3
    assert "Doc9" in citas
    assert "Doc0" not in citas
