"""Unico punto del proyecto que decide que proveedor de LLM genera las respuestas.

El resto del sistema (agent.py, tools.py, api.py, evaluate.py) solo conoce
`BaseChatModel` de LangChain a traves de `get_chat_model()`; ninguno importa
Gemini u OpenAI directamente. Cambiar de proveedor es cuestion de
`LLM_PROVIDER` en `.env`, no de tocar controladores/retrievers/logica de
negocio.

Los embeddings (vectorstore.get_embeddings) son independientes de este
modulo: siempre corren localmente via sentence-transformers, sin importar
que proveedor generativo este activo.
"""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel

from uis_agent.settings import AgentSettings


def get_chat_model(settings: AgentSettings) -> BaseChatModel:
    settings.require_llm_credentials()

    provider = settings.llm_provider
    if provider == "gemini":
        return _build_gemini(settings)
    if provider == "openai":
        return _build_openai(settings)
    raise ValueError(f"LLM_PROVIDER no soportado: {settings.llm_provider!r} (usar 'gemini' u 'openai')")


def _build_gemini(settings: AgentSettings) -> BaseChatModel:
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.google_api_key,
        temperature=settings.gemini_temperature,
    )


def _build_openai(settings: AgentSettings) -> BaseChatModel:
    from langchain_openai import ChatOpenAI
    from pydantic import SecretStr

    return ChatOpenAI(
        model=settings.openai_chat_model,
        api_key=SecretStr(settings.openai_api_key),
        temperature=settings.gemini_temperature,
    )
