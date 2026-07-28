"""Configuracion del agente RAG via variables de entorno / .env.

Los ajustes propios del pipeline (chunking, rutas, OCR) usan el prefijo
`AGENT_` para no chocar con las variables `UIS_` de Fase 0. Las variables
del *proveedor de LLM generativo* (`LLM_PROVIDER`, `COHERE_API_KEY`,
`GOOGLE_API_KEY`, `OPENAI_API_KEY`, etc.) se leen sin prefijo, tal como se
definen en `.env.example`.

Los embeddings NUNCA dependen de este proveedor: se generan localmente
(`sentence-transformers`, ver `vectorstore.get_embeddings`), sin API key ni
llamadas de red, independientemente de que proveedor genere el chat.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- Proveedor de LLM generativo (unico punto de eleccion: ver llm.py) ---
    # Sin prefijo AGENT_: estas variables se comparten tal cual con el resto
    # del stack (son las que documenta .env.example y las que usaria
    # cualquier integracion externa que solo conozca LLM_PROVIDER/COHERE_API_KEY).
    llm_provider: str = Field(default="cohere", validation_alias="LLM_PROVIDER")
    llm_temperature: float = Field(default=0.1, ge=0, validation_alias="LLM_TEMPERATURE")

    # Cohere: predeterminado. Capa gratuita ("trial key") mas generosa que la
    # de Gemini para este proyecto (ver README > Fase 1 > proveedor de LLM).
    cohere_api_key: str = Field(default="", validation_alias="COHERE_API_KEY")
    cohere_model: str = Field(default="command-a-03-2025", validation_alias="COHERE_MODEL")

    # Gemini y OpenAI quedan disponibles como proveedores alternativos (NO
    # obligatorios, NO predeterminados). No se valida su presencia salvo que
    # se seleccione explicitamente LLM_PROVIDER=gemini/openai.
    google_api_key: str = Field(default="", validation_alias="GOOGLE_API_KEY")
    gemini_model: str = Field(default="gemini-3-flash-preview", validation_alias="GEMINI_MODEL")

    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")
    openai_chat_model: str = Field(default="gpt-4o-mini", validation_alias="OPENAI_CHAT_MODEL")

    # --- Embeddings locales (sentence-transformers, sin API key) ---
    embedding_model: str = Field(default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=150, ge=0)
    # Con ~9800 fragmentos indexados, top_k bajo dejaba fuera respuestas
    # correctas que existian pero rankeaban mas abajo. Caso real: el
    # fragmento del Estatuto General con el Articulo 2 (naturaleza juridica
    # de la UIS) contiene la respuesta literal, pero rankeo #31 para una
    # consulta claramente relevante -- el chunk arranca con boilerplate
    # legal (fecha, "EL CONSEJO SUPERIOR...") que diluye la similitud antes
    # de llegar al texto util. Es una limitacion del modelo de embeddings
    # (paraphrase-multilingual-MiniLM-L12-v2, no optimizado para retrieval)
    # mas que del pipeline; top_k mas alto es la mitigacion inmediata. Un
    # modelo dedicado a retrieval (ej. multilingual-e5) probablemente
    # necesitaria un top_k mucho menor -- queda como mejora futura, ver
    # limitaciones en el README.
    retriever_top_k: int = Field(default=30, gt=0)
    # Distancia L2 maxima (Chroma `similarity_search_with_score`, menor =
    # mas similar) para aceptar un fragmento como evidencia real. Calibrado
    # empiricamente con el modelo de embeddings actual: preguntas dentro del
    # dominio UIS puntuan ~6-8, preguntas fuera de dominio (ej. "quien fue
    # Simon Bolivar") puntuan ~19-33. Es el guardrail de mas peso del agente:
    # si nada pasa este umbral, `buscar_en_documentos` NO devuelve
    # fragmentos y `agent.py` fuerza una respuesta de "sin evidencia" a
    # nivel de codigo, sin depender de que el LLM decida abstenerse.
    retriever_max_distance: float = Field(default=12.0, gt=0)
    # Cuantas fuentes distintas citar como maximo por respuesta. Separado de
    # retriever_top_k a proposito: el LLM recibe hasta top_k fragmentos como
    # contexto (recall alto, mejor probabilidad de encontrar la respuesta
    # correcta), pero solo se citan los N mas relevantes por distancia
    # (precision alta, evita listas de 30 fuentes casi todas irrelevantes).
    citation_max_sources: int = Field(default=6, gt=0)

    vectorstore_dir: Path = Field(default=Path("data/vectorstore"))
    downloads_dir: Path = Field(default=Path("data/downloads"))
    eval_dir: Path = Field(default=Path("data/eval"))
    catalog_database_url: str = Field(default="sqlite:///data/catalog/uis_sources.db")

    ocr_language: str = Field(default="spa")
    # Si una pagina extrae menos caracteres que esto con pypdf, se asume
    # que no tiene texto nativo y se hace fallback a OCR.
    ocr_min_chars_per_page: int = Field(default=20, ge=0)

    @model_validator(mode="after")
    def _normalize_provider(self) -> AgentSettings:
        self.llm_provider = self.llm_provider.strip().lower()
        return self

    def require_llm_credentials(self) -> None:
        """Valida la API key del proveedor generativo seleccionado (y solo esa).

        Se llama explicitamente antes de construir el chat model (ver
        `llm.get_chat_model`), no en la carga de `AgentSettings`: el resto
        del pipeline (ingesta, embeddings locales, indexado) no requiere
        ninguna API key y debe poder correr sin ellas.
        """
        if self.llm_provider == "cohere" and not self.cohere_api_key:
            raise RuntimeError(
                "LLM_PROVIDER=cohere requiere COHERE_API_KEY configurada en .env"
            )
        if self.llm_provider == "gemini" and not self.google_api_key:
            raise RuntimeError(
                "LLM_PROVIDER=gemini requiere GOOGLE_API_KEY configurada en .env"
            )
        if self.llm_provider == "openai" and not self.openai_api_key:
            raise RuntimeError(
                "LLM_PROVIDER=openai requiere OPENAI_API_KEY configurada en .env"
            )

    @property
    def manifest_path(self) -> Path:
        return self.downloads_dir / "manifest.json"

    def ensure_dirs(self) -> None:
        for path in (self.vectorstore_dir, self.eval_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_agent_settings() -> AgentSettings:
    return AgentSettings()
