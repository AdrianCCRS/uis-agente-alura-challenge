"""Agente RAG: LLM (via llm.get_chat_model) + tools (via tools.build_tools).

El LLM generativo nunca ve los ~300 documentos completos ni decide, por si
solo, si una respuesta esta fundamentada: hay dos guardrails aplicados en
CODIGO (no solo en el prompt), pensados para que preguntas fuera de dominio
(ej. "¿quien fue Simon Bolivar?") no puedan colarse aunque el LLM decida no
seguir las instrucciones del prompt:

1. `buscar_en_documentos` (ver tools.py) filtra por distancia de embedding
   (`AGENT_RETRIEVER_MAX_DISTANCE`); preguntas fuera de dominio no pasan el
   filtro y la tool no entrega fragmentos utilizables.
2. `RagAgent._finalize` es el backstop: si al terminar la conversacion no se
   registro NINGUNA evidencia real (ni fragmentos que pasaron el filtro, ni
   una consulta agregada al catalogo via `contar_recursos`/
   `listar_organismos_emisores`), la respuesta del LLM se DESCARTA por
   completo y se reemplaza por un rechazo fijo -- sin importar que haya
   dicho el modelo, incluso si nunca invoco ninguna herramienta.

Las citas tampoco las redacta el LLM: se construyen deterministicamente en
codigo a partir de los fragmentos que realmente pasaron el filtro de
relevancia (ver `_build_citations`), con titulo y URL reales.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from uis_agent.llm import get_chat_model
from uis_agent.settings import AgentSettings
from uis_agent.tools import RetrievalTracker, build_tools

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """Eres el asistente administrativo de la Universidad Industrial de \
Santander (UIS). Respondes preguntas sobre acuerdos, reglamentos, estatutos, \
manuales y politicas institucionales, apoyandote EXCLUSIVAMENTE en la \
evidencia que recuperes con tus herramientas. No respondes preguntas de \
cultura general, historia, geografia u otros temas fuera de la normativa \
de la UIS, aunque conozcas la respuesta.

Reglas estrictas:
1. Antes de responder cualquier pregunta sobre el contenido de un documento, \
usa la herramienta `buscar_en_documentos` para obtener fragmentos reales. \
Para preguntas de conteo/estadistica usa `contar_recursos` o \
`listar_organismos_emisores` en su lugar.
2. Responde SOLO con lo que este respaldado por los fragmentos recuperados. \
Nunca inventes fechas, numeros de acuerdo, articulos, plazos ni requisitos \
que no aparezcan textualmente en la evidencia.
3. Si `buscar_en_documentos` indica que no hay fragmentos relevantes, o si \
la evidencia recuperada no es suficiente para responder con certeza, dilo \
explicitamente ("No encontre evidencia suficiente en los documentos \
indexados para responder esto con certeza") en vez de adivinar o de \
responder con tu conocimiento general.
4. No escribas tu una seccion de fuentes/citas: el sistema la agrega \
automaticamente a partir de lo que realmente recuperaste. Concentrate solo \
en responder con precision.
5. Responde en espanol, de forma clara y concisa."""

_REFUSAL_MESSAGE = "No encontré evidencia suficiente en los documentos indexados para responder esto con certeza."

_REFUSAL_PATTERNS = (
    "no encontr",
    "no tengo evidencia",
    "no tengo acceso",
    "no puedo responder",
    "no hay evidencia",
    "no dispongo de",
)

_FUENTES_HEADER_RE = re.compile(r"\n\s*\**fuentes\**\s*:", re.IGNORECASE)
_RETRY_DELAY_RE = re.compile(r"retry.{0,15}?(\d+(?:\.\d+)?)\s*s", re.IGNORECASE)


def _looks_like_refusal(texto: str) -> bool:
    lowered = texto.lower()
    return any(patron in lowered for patron in _REFUSAL_PATTERNS)


def _strip_llm_citations(texto: str) -> str:
    """Quita cualquier seccion de fuentes que el LLM haya escrito por su
    cuenta (a pesar de la instruccion de no hacerlo): las citas reales las
    agrega `_build_citations` a partir de los fragmentos realmente usados."""
    match = _FUENTES_HEADER_RE.search(texto)
    if match:
        return texto[: match.start()].rstrip()
    return texto.rstrip()


def _build_citations(chunks: list[tuple[Document, float]], *, max_fuentes: int) -> str:
    """Cita solo los fragmentos MAS relevantes (menor distancia), aunque el
    LLM haya recibido muchos mas como contexto para maximizar recall: recall
    alto para responder, precision alta para lo que se cita."""
    ordenados = sorted(chunks, key=lambda par: par[1])
    vistas: set[tuple[object, object]] = set()
    lineas = ["**Fuentes:**"]
    for doc, _distancia in ordenados:
        if len(lineas) > max_fuentes:
            break
        meta = doc.metadata
        clave = (meta.get("resource_id"), meta.get("pagina"))
        if clave in vistas:
            continue
        vistas.add(clave)
        titulo = meta.get("titulo", "sin titulo")
        url = meta.get("url")
        categoria = meta.get("categoria")
        anio = meta.get("anio")
        pagina = meta.get("pagina")
        enlace = f"[{titulo}]({url})" if url else titulo
        detalle = ", ".join(str(v) for v in (categoria, anio) if v)
        lineas.append(f"- {enlace} ({detalle}), pág. {pagina}" if detalle else f"- {enlace}, pág. {pagina}")
    return "\n".join(lineas)


def _extract_text(content: str | list) -> str:
    """Normaliza `AIMessage.content`: algunos proveedores (ej. Gemini 3 con
    thought signatures) devuelven una lista de bloques estructurados
    ({"type": "text", "text": ..., "extras": {...}}) en vez de un str plano."""
    if isinstance(content, str):
        return content
    partes = []
    for bloque in content:
        if isinstance(bloque, str):
            partes.append(bloque)
        elif isinstance(bloque, dict) and bloque.get("type") == "text":
            partes.append(bloque.get("text", ""))
    return "".join(partes).strip()


@dataclass
class AgentAnswer:
    respuesta: str
    pasos_herramientas: list[dict] = field(default_factory=list)


_STATS_TOOLS = {"contar_recursos", "listar_organismos_emisores"}


class RagAgent:
    """Loop manual de tool-calling (mas transparente/depurable que AgentExecutor
    para este alcance: pocas tools, una sola vuelta de herramientas típica)."""

    def __init__(self, settings: AgentSettings, *, max_tool_rounds: int = 4) -> None:
        self._settings = settings
        self._tracker = RetrievalTracker()
        self._tools = build_tools(settings, self._tracker)
        self._tools_by_name = {t.name: t for t in self._tools}
        self._llm = get_chat_model(settings).bind_tools(self._tools)
        self._max_tool_rounds = max_tool_rounds

    def ask_with_retry(self, pregunta: str, *, max_retries: int = 2) -> AgentAnswer:
        """Como `ask`, pero reintenta ante errores del proveedor de LLM
        (rate limit, timeouts, cortes transitorios), respetando el
        `retryDelay` que la API devuelve en el mensaje de error cuando
        puede extraerse. Usado por la API HTTP y por `evaluate.py` -- un
        error de proveedor no debe convertirse en un 500 sin mas contexto
        ni en perder todo el progreso de una evaluacion larga."""
        for attempt in range(max_retries + 1):
            try:
                return self.ask(pregunta)
            except Exception as exc:  # noqa: BLE001 - errores de proveedor son heterogeneos entre SDKs
                if attempt == max_retries:
                    raise
                match = _RETRY_DELAY_RE.search(str(exc))
                delay = float(match.group(1)) + 2 if match else 15.0 * (attempt + 1)
                logger.warning(
                    "Fallo al consultar el agente (intento %d/%d), reintentando en %.0fs: %s",
                    attempt + 1,
                    max_retries,
                    delay,
                    exc,
                )
                time.sleep(delay)
        raise RuntimeError("inalcanzable")  # pragma: no cover

    def ask(self, pregunta: str) -> AgentAnswer:
        self._tracker.reset()
        messages: list = [SystemMessage(content=_SYSTEM_PROMPT), HumanMessage(content=pregunta)]
        pasos: list[dict] = []

        for _ in range(self._max_tool_rounds):
            response = self._llm.invoke(messages)
            messages.append(response)

            tool_calls = getattr(response, "tool_calls", None) or []
            if not tool_calls:
                return self._finalize(_extract_text(response.content), pasos)

            for call in tool_calls:
                tool_fn = self._tools_by_name.get(call["name"])
                if tool_fn is None:
                    resultado = f"Herramienta desconocida: {call['name']}"
                else:
                    resultado = tool_fn.invoke(call["args"])
                pasos.append({"herramienta": call["name"], "args": call["args"], "resultado": resultado})
                messages.append(ToolMessage(content=str(resultado), tool_call_id=call["id"]))

        # Se agotaron las rondas de herramientas: se pide una respuesta final sin mas tools.
        final = self._llm.invoke(messages)
        return self._finalize(_extract_text(final.content), pasos)

    def _finalize(self, respuesta: str, pasos: list[dict]) -> AgentAnswer:
        hay_estadisticas = any(p["herramienta"] in _STATS_TOOLS for p in pasos)
        fundamentada = bool(self._tracker.chunks) or hay_estadisticas

        if not fundamentada:
            # Backstop de codigo: sin evidencia real registrada (ni fragmentos
            # que pasaron el filtro de relevancia, ni una consulta agregada al
            # catalogo), la respuesta del LLM se descarta por completo --
            # incluso si nunca invoco ninguna herramienta.
            return AgentAnswer(respuesta=_REFUSAL_MESSAGE, pasos_herramientas=pasos)

        if self._tracker.chunks and not _looks_like_refusal(respuesta):
            respuesta = _strip_llm_citations(respuesta)
            citas = _build_citations(self._tracker.chunks, max_fuentes=self._settings.citation_max_sources)
            respuesta = f"{respuesta}\n\n{citas}"

        return AgentAnswer(respuesta=respuesta, pasos_herramientas=pasos)


def build_agent(settings: AgentSettings) -> RagAgent:
    return RagAgent(settings)
