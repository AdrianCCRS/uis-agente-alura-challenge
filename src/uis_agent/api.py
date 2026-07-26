"""API REST (FastAPI) del agente RAG. Unico consumidor externo del agente;
no importa Gemini/OpenAI ni el vectorstore directamente (ver agent.py/llm.py)."""

from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from uis_agent.agent import RagAgent, build_agent
from uis_agent.settings import get_agent_settings

app = FastAPI(
    title="Agente UIS",
    description="Responde preguntas sobre los documentos administrativos catalogados en Fase 0.",
    version="0.1.0",
)


@lru_cache
def _get_agent() -> RagAgent:
    settings = get_agent_settings()
    settings.require_llm_credentials()
    return build_agent(settings)


class ChatRequest(BaseModel):
    pregunta: str


class ChatResponse(BaseModel):
    respuesta: str
    pasos_herramientas: list[dict]


@app.get("/health")
def health() -> dict:
    settings = get_agent_settings()
    return {"status": "ok", "llm_provider": settings.llm_provider}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    if not request.pregunta.strip():
        raise HTTPException(status_code=422, detail="La pregunta no puede estar vacia.")
    try:
        agent = _get_agent()
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    answer = agent.ask(request.pregunta)
    return ChatResponse(respuesta=answer.respuesta, pasos_herramientas=answer.pasos_herramientas)
