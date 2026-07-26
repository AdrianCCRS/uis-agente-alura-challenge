"""Agente RAG: LLM (via llm.get_chat_model) + tools (via tools.build_tools).

El LLM generativo nunca ve los 300 documentos completos ni redacta citas
libremente: solo recibe la pregunta, el system prompt y los fragmentos que
el propio LLM decide recuperar invocando `buscar_en_documentos` (que a su
vez consulta el retriever de Chroma). Las fuentes citadas en la respuesta
final se derivan de los metadatos reales devueltos por esa tool, no de lo
que el modelo "recuerde" o invente.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from uis_agent.llm import get_chat_model
from uis_agent.settings import AgentSettings
from uis_agent.tools import build_tools

_SYSTEM_PROMPT = """Eres el asistente administrativo de la Universidad Industrial de \
Santander (UIS). Respondes preguntas sobre acuerdos, reglamentos, estatutos, \
manuales y politicas institucionales, apoyandote EXCLUSIVAMENTE en la \
evidencia que recuperes con tus herramientas.

Reglas estrictas:
1. Antes de responder cualquier pregunta sobre el contenido de un documento, \
usa la herramienta `buscar_en_documentos` para obtener fragmentos reales. \
Para preguntas de conteo/estadistica usa `contar_recursos` o \
`listar_organismos_emisores` en su lugar.
2. Responde SOLO con lo que este respaldado por los fragmentos recuperados. \
Nunca inventes fechas, numeros de acuerdo, articulos, plazos ni requisitos \
que no aparezcan textualmente en la evidencia.
3. Si la evidencia recuperada no es suficiente para responder con certeza, \
dilo explicitamente ("No encontre evidencia suficiente en los documentos \
indexados para responder esto con certeza") en vez de adivinar.
4. Al final de tu respuesta, incluye una seccion "Fuentes:" listando el \
titulo, categoria/anio y url de cada fragmento que usaste (tal como \
aparecen en los resultados de `buscar_en_documentos`, no los inventes).
5. Responde en espanol, de forma clara y concisa."""


@dataclass
class AgentAnswer:
    respuesta: str
    pasos_herramientas: list[dict] = field(default_factory=list)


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


class RagAgent:
    """Loop manual de tool-calling (mas transparente/depurable que AgentExecutor
    para este alcance: pocas tools, una sola vuelta de herramientas típica)."""

    def __init__(self, settings: AgentSettings, *, max_tool_rounds: int = 4) -> None:
        self._settings = settings
        self._tools = build_tools(settings)
        self._tools_by_name = {t.name: t for t in self._tools}
        self._llm = get_chat_model(settings).bind_tools(self._tools)
        self._max_tool_rounds = max_tool_rounds

    def ask(self, pregunta: str) -> AgentAnswer:
        messages: list = [SystemMessage(content=_SYSTEM_PROMPT), HumanMessage(content=pregunta)]
        pasos: list[dict] = []

        for _ in range(self._max_tool_rounds):
            response = self._llm.invoke(messages)
            messages.append(response)

            tool_calls = getattr(response, "tool_calls", None) or []
            if not tool_calls:
                return AgentAnswer(respuesta=_extract_text(response.content), pasos_herramientas=pasos)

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
        return AgentAnswer(respuesta=_extract_text(final.content), pasos_herramientas=pasos)


def build_agent(settings: AgentSettings) -> RagAgent:
    return RagAgent(settings)
