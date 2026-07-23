"""Modelos de dominio (Pydantic) para el catalogo de fuentes UIS.

Estos modelos son la representacion en memoria de lo que luego se persiste
en SQLite (ver `database.py`). Se usan tambien para validar la configuracion
de semillas y para dar forma tipada a los resultados que consume `exporter.py`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ResourceType(StrEnum):
    HTML = "html"
    PDF = "pdf"
    DOC = "doc"
    DOCX = "docx"
    XLS = "xls"
    XLSX = "xlsx"
    CSV = "csv"
    TXT = "txt"
    ZIP = "zip"
    OTHER = "other"


class AccessStatus(StrEnum):
    AVAILABLE = "available"
    REDIRECTED = "redirected"
    FORBIDDEN = "forbidden"
    MISDIRECTED = "misdirected"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    SERVER_ERROR = "server_error"
    TIMEOUT = "timeout"
    SSL_ERROR = "ssl_error"
    INVALID_CONTENT = "invalid_content"
    UNKNOWN = "unknown"


class Priority(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ResourceCategory(StrEnum):
    CALENDARIO = "calendario"
    REGLAMENTO = "reglamento"
    ACUERDO = "acuerdo"
    RESOLUCION = "resolucion"
    ESTATUTO = "estatuto"
    POLITICA = "politica"
    MANUAL = "manual"
    PROCESO = "proceso"
    PROCEDIMIENTO = "procedimiento"
    TRAMITE = "tramite"
    FORMATO = "formato"
    GUIA = "guia"
    CIRCULAR = "circular"
    INSTITUCIONAL = "institucional"
    PREGUNTA_FRECUENTE = "pregunta_frecuente"
    OTRO = "otro"


class SeedPage(BaseModel):
    """Una entrada de config/seed_pages.yaml."""

    model_config = ConfigDict(frozen=True)

    name: str
    slug: str
    url: str
    category: str
    priority: Priority = Priority.MEDIUM
    max_depth: int = Field(default=1, ge=0)
    enabled: bool = True


class DomainRules(BaseModel):
    """Contenido de config/allowed_domains.yaml."""

    allowed: list[str] = Field(default_factory=list)
    excluded_path_patterns: list[str] = Field(default_factory=list)
    excluded_domains: list[str] = Field(default_factory=list)


class ExtractedMetadata(BaseModel):
    """Resultado de metadata.py: lo que se pudo inferir de un enlace/pagina."""

    tipo_documento: str | None = None
    numero_documento: str | None = None
    anio: int | None = None
    fecha_documento: datetime | None = None
    organismo_emisor: str | None = None
    sede: str | None = None
    poblacion: str | None = None
    categoria: ResourceCategory = ResourceCategory.OTRO
    subcategoria: str | None = None
    requiere_revision_manual: bool = False


class Resource(BaseModel):
    """Un recurso catalogado (fila de la tabla `resources`)."""

    id: str
    titulo: str | None = None
    url: str
    url_normalizada: str
    url_final: str | None = None
    pagina_origen: str | None = None
    dominio: str

    tipo_recurso: ResourceType = ResourceType.OTHER
    content_type: str | None = None

    categoria: ResourceCategory = ResourceCategory.OTRO
    subcategoria: str | None = None
    organismo_emisor: str | None = None
    tipo_documento: str | None = None
    numero_documento: str | None = None
    anio: int | None = None
    fecha_documento: datetime | None = None
    sede: str | None = None
    poblacion: str | None = None

    prioridad: Priority = Priority.MEDIUM
    estado_acceso: AccessStatus = AccessStatus.UNKNOWN
    codigo_http: int | None = None
    profundidad: int = 0
    tamano_bytes: int | None = None
    nombre_archivo: str | None = None

    requires_browser: bool = False

    fecha_descubrimiento: datetime = Field(default_factory=_utcnow)
    fecha_verificacion: datetime | None = None

    requiere_revision_manual: bool = False
    posible_duplicado: bool = False
    url_canonica: str | None = None
    observaciones: str | None = None


class ResourceOrigin(BaseModel):
    """Una pagina desde la que se descubrio un recurso (tabla resource_origins)."""

    resource_id: str
    pagina_origen: str
    texto_enlace: str | None = None
    profundidad: int = 0
    fecha_descubrimiento: datetime = Field(default_factory=_utcnow)


class RequestError(BaseModel):
    """Un error de red/HTTP registrado durante el rastreo."""

    url: str
    dominio: str
    codigo_http: int | None = None
    tipo_error: str
    mensaje: str | None = None
    intento: int = 1
    fecha: datetime = Field(default_factory=_utcnow)
    crawl_run_id: str | None = None


class DuplicateCandidate(BaseModel):
    """Un posible duplicado detectado entre dos recursos (sin eliminar nada)."""

    resource_id: str
    duplicate_of_resource_id: str
    nivel: str
    detalle: str | None = None
    fecha: datetime = Field(default_factory=_utcnow)


class CrawlRun(BaseModel):
    id: str
    fecha_inicio: datetime = Field(default_factory=_utcnow)
    fecha_fin: datetime | None = None
    seeds_ejecutadas: list[str] = Field(default_factory=list)
    max_depth_override: int | None = None
    total_recursos_nuevos: int = 0
    total_recursos_actualizados: int = 0
    total_errores: int = 0
    estado: str = "en_progreso"
