"""Herramientas (tools) que el agente puede invocar.

Dos tipos, ambos de solo lectura:

- `buscar_en_documentos`: consulta el retriever de LangChain sobre la base
  vectorial Chroma (embeddings locales) y devuelve fragmentos + metadatos
  reales para fundamentar la respuesta. Filtra por distancia de embedding
  (`AGENT_RETRIEVER_MAX_DISTANCE`): fragmentos por debajo de la relevancia
  minima se descartan, y si ninguno pasa el filtro se devuelve un aviso
  explicito de "sin evidencia" en vez de fragmentos poco relacionados.
  Los fragmentos que SI pasan el filtro se registran en `RetrievalTracker`,
  que `agent.py` usa para construir las citas de forma deterministica (el
  LLM nunca redacta la lista de fuentes por su cuenta, ver agent.py).
- `contar_recursos` / `listar_organismos_emisores`: consultas agregadas
  simples contra el catalogo SQLite de Fase 0 (`uis_catalog.database`), sin
  SQL arbitrario, para preguntas que el RAG por si solo no puede responder
  bien (conteos, listados).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.documents import Document
from langchain_core.tools import tool
from sqlalchemy import func, select

from uis_agent.settings import AgentSettings
from uis_agent.vectorstore import get_vectorstore

SIN_EVIDENCIA_RELEVANTE = (
    "No se encontraron fragmentos suficientemente relevantes en los documentos "
    "indexados para esta consulta. No respondas con conocimiento general: indica "
    "que no hay evidencia suficiente en el catalogo."
)


@dataclass
class RetrievalTracker:
    """Registra, por cada llamada a `ask()` del agente, los fragmentos que
    realmente pasaron el filtro de relevancia (con su distancia). `agent.py`
    lo usa como fuente unica de verdad para decidir si una respuesta esta
    fundamentada y para construir la lista de citas -- nunca se confia en
    que el LLM las escriba bien (ver observaciones sobre Cohere en el
    README, seccion 20). Se guarda la distancia ademas del documento porque
    el LLM recibe muchos fragmentos para maximizar recall (top_k alto), pero
    solo se citan los mas relevantes: recall para contexto, precision para
    citas."""

    chunks: list[tuple[Document, float]] = field(default_factory=list)

    def reset(self) -> None:
        self.chunks.clear()

    def record(self, docs_con_distancia: list[tuple[Document, float]]) -> None:
        self.chunks.extend(docs_con_distancia)


def build_tools(settings: AgentSettings, tracker: RetrievalTracker) -> list:
    """Construye las tools con `settings`/`tracker` cerrados sobre su implementacion."""
    from uis_catalog import database

    engine = database.get_engine(settings.catalog_database_url)
    vectorstore = get_vectorstore(settings)

    @tool
    def buscar_en_documentos(consulta: str) -> str:
        """Busca fragmentos relevantes en los documentos administrativos indexados
        (acuerdos, reglamentos, estatutos, manuales, politicas, etc. de la UIS).
        Usa esta herramienta para cualquier pregunta sobre el CONTENIDO de un
        documento (que dice, que exige, que establece). Devuelve los fragmentos
        recuperados junto con su fuente (titulo, categoria, url, pagina) para
        poder citarlos. Si no hay fragmentos relevantes, devuelve un aviso claro
        que se debe respetar: no inventes una respuesta con conocimiento general."""
        candidatos = vectorstore.similarity_search_with_score(consulta, k=settings.retriever_top_k)
        relevantes = [(doc, distancia) for doc, distancia in candidatos if distancia <= settings.retriever_max_distance]

        if not relevantes:
            return SIN_EVIDENCIA_RELEVANTE

        tracker.record(relevantes)

        partes = []
        for i, (doc, _distancia) in enumerate(relevantes, start=1):
            meta = doc.metadata
            fuente = (
                f"[{i}] {meta.get('titulo', 'sin titulo')} "
                f"(categoria={meta.get('categoria')}, anio={meta.get('anio')}, "
                f"pagina={meta.get('pagina')}, origen_texto={meta.get('texto_origen')}, "
                f"url={meta.get('url')})"
            )
            partes.append(f"{fuente}\n{doc.page_content}")
        return "\n\n---\n\n".join(partes)

    @tool
    def contar_recursos(
        categoria: str | None = None, anio: int | None = None, tipo_documento: str | None = None
    ) -> str:
        """Cuenta cuantos recursos hay en el catalogo de Fase 0 que cumplan los
        filtros dados (categoria, anio, tipo_documento). Usa esta herramienta
        para preguntas de conteo/estadistica (ej. 'cuantos acuerdos hay del
        2024'), NO para preguntas sobre el contenido de un documento especifico."""
        stmt = select(func.count(database.resources.c.id))
        if categoria:
            stmt = stmt.where(database.resources.c.categoria == categoria)
        if anio:
            stmt = stmt.where(database.resources.c.anio == anio)
        if tipo_documento:
            stmt = stmt.where(database.resources.c.tipo_documento == tipo_documento)
        with engine.connect() as conn:
            total = conn.execute(stmt).scalar_one()
        filtros = ", ".join(
            f"{k}={v}" for k, v in [("categoria", categoria), ("anio", anio), ("tipo_documento", tipo_documento)] if v
        )
        return f"Total de recursos ({filtros or 'sin filtros'}): {total}"

    @tool
    def listar_organismos_emisores() -> str:
        """Lista los organismos emisores presentes en el catalogo (ej. Consejo
        Academico, Consejo Superior) junto con cuantos recursos tiene cada uno.
        Usa esta herramienta cuando pregunten quien emite/expide los documentos."""
        stmt = (
            select(database.resources.c.organismo_emisor, func.count(database.resources.c.id))
            .where(database.resources.c.organismo_emisor.is_not(None))
            .group_by(database.resources.c.organismo_emisor)
            .order_by(func.count(database.resources.c.id).desc())
        )
        with engine.connect() as conn:
            rows = conn.execute(stmt).all()
        if not rows:
            return "No hay organismos emisores registrados en el catalogo."
        return "\n".join(f"{organismo}: {total}" for organismo, total in rows)

    return [buscar_en_documentos, contar_recursos, listar_organismos_emisores]
