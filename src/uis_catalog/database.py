"""Persistencia en SQLite via SQLAlchemy Core.

Todas las escrituras son idempotentes: correr el mismo crawl dos veces no
duplica filas. Los recursos se identifican por `id` (SHA-256 de la URL
normalizada) y se actualizan con UPSERT; los origenes, errores y duplicados
usan restricciones UNIQUE para evitar filas repetidas entre ejecuciones.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from uis_catalog.models import CrawlRun, DuplicateCandidate, RequestError, Resource, ResourceOrigin, SeedPage

metadata = MetaData()

crawl_runs = Table(
    "crawl_runs",
    metadata,
    Column("id", String, primary_key=True),
    Column("fecha_inicio", DateTime, nullable=False),
    Column("fecha_fin", DateTime, nullable=True),
    Column("seeds_ejecutadas", String, nullable=True),  # JSON list
    Column("max_depth_override", Integer, nullable=True),
    Column("total_recursos_nuevos", Integer, default=0),
    Column("total_recursos_actualizados", Integer, default=0),
    Column("total_errores", Integer, default=0),
    Column("estado", String, default="en_progreso"),
)

seed_pages = Table(
    "seed_pages",
    metadata,
    Column("slug", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("url", String, nullable=False),
    Column("category", String, nullable=False),
    Column("priority", String, nullable=False),
    Column("max_depth", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("last_crawled_at", DateTime, nullable=True),
    Column("last_crawl_run_id", String, nullable=True),
)

resources = Table(
    "resources",
    metadata,
    Column("id", String, primary_key=True),
    Column("titulo", String, nullable=True),
    Column("url", String, nullable=False),
    Column("url_normalizada", String, nullable=False),
    Column("url_final", String, nullable=True),
    Column("pagina_origen", String, nullable=True),
    Column("dominio", String, nullable=False),
    Column("tipo_recurso", String, nullable=False),
    Column("content_type", String, nullable=True),
    Column("categoria", String, nullable=False),
    Column("subcategoria", String, nullable=True),
    Column("organismo_emisor", String, nullable=True),
    Column("tipo_documento", String, nullable=True),
    Column("numero_documento", String, nullable=True),
    Column("anio", Integer, nullable=True),
    Column("fecha_documento", DateTime, nullable=True),
    Column("sede", String, nullable=True),
    Column("poblacion", String, nullable=True),
    Column("prioridad", String, nullable=False),
    Column("estado_acceso", String, nullable=False),
    Column("codigo_http", Integer, nullable=True),
    Column("profundidad", Integer, nullable=False, default=0),
    Column("tamano_bytes", Integer, nullable=True),
    Column("nombre_archivo", String, nullable=True),
    Column("requires_browser", Boolean, nullable=False, default=False),
    Column("fecha_descubrimiento", DateTime, nullable=False),
    Column("fecha_verificacion", DateTime, nullable=True),
    Column("requiere_revision_manual", Boolean, nullable=False, default=False),
    Column("posible_duplicado", Boolean, nullable=False, default=False),
    Column("url_canonica", String, nullable=True),
    Column("observaciones", String, nullable=True),
)

resource_origins = Table(
    "resource_origins",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("resource_id", String, nullable=False),
    Column("pagina_origen", String, nullable=False),
    Column("texto_enlace", String, nullable=True),
    Column("profundidad", Integer, nullable=False, default=0),
    Column("fecha_descubrimiento", DateTime, nullable=False),
    sqlite_autoincrement=True,
)

request_errors = Table(
    "request_errors",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("url", String, nullable=False),
    Column("dominio", String, nullable=False),
    Column("codigo_http", Integer, nullable=True),
    Column("tipo_error", String, nullable=False),
    Column("mensaje", String, nullable=True),
    Column("intento", Integer, nullable=False, default=1),
    Column("fecha", DateTime, nullable=False),
    Column("crawl_run_id", String, nullable=True),
    sqlite_autoincrement=True,
)

duplicate_candidates = Table(
    "duplicate_candidates",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("resource_id", String, nullable=False),
    Column("duplicate_of_resource_id", String, nullable=False),
    Column("nivel", String, nullable=False),
    Column("detalle", String, nullable=True),
    Column("fecha", DateTime, nullable=False),
    sqlite_autoincrement=True,
)


def get_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite:///") and database_url != "sqlite:///:memory:":
        db_path = Path(database_url.removeprefix("sqlite:///"))
        db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(database_url, future=True)


def init_db(engine: Engine) -> None:
    metadata.create_all(engine, checkfirst=True)


def upsert_seed_page(engine: Engine, seed: SeedPage) -> None:
    stmt = sqlite_insert(seed_pages).values(
        slug=seed.slug,
        name=seed.name,
        url=seed.url,
        category=seed.category,
        priority=seed.priority.value,
        max_depth=seed.max_depth,
        enabled=seed.enabled,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[seed_pages.c.slug],
        set_={
            "name": stmt.excluded.name,
            "url": stmt.excluded.url,
            "category": stmt.excluded.category,
            "priority": stmt.excluded.priority,
            "max_depth": stmt.excluded.max_depth,
            "enabled": stmt.excluded.enabled,
        },
    )
    with engine.begin() as conn:
        conn.execute(stmt)


def mark_seed_crawled(engine: Engine, slug: str, *, crawl_run_id: str, when) -> None:
    with engine.begin() as conn:
        conn.execute(
            seed_pages.update()
            .where(seed_pages.c.slug == slug)
            .values(last_crawled_at=when, last_crawl_run_id=crawl_run_id)
        )


def upsert_resource(engine: Engine, resource: Resource) -> bool:
    """Inserta o actualiza un recurso. Devuelve True si era nuevo."""
    with engine.begin() as conn:
        existing = conn.execute(
            select(resources.c.id, resources.c.fecha_descubrimiento).where(resources.c.id == resource.id)
        ).first()
        is_new = existing is None

        values = _resource_to_row(resource)
        if not is_new and existing is not None:
            # Conservar la fecha de descubrimiento original.
            values["fecha_descubrimiento"] = existing.fecha_descubrimiento

        stmt = sqlite_insert(resources).values(**values)
        update_cols = {k: v for k, v in values.items() if k not in ("id", "fecha_descubrimiento")}
        stmt = stmt.on_conflict_do_update(index_elements=[resources.c.id], set_=update_cols)
        conn.execute(stmt)
        return is_new


def _resource_to_row(resource: Resource) -> dict:
    data = resource.model_dump()
    for enum_field in ("tipo_recurso", "categoria", "prioridad", "estado_acceso"):
        value = data.get(enum_field)
        data[enum_field] = value.value if value is not None and hasattr(value, "value") else value
    return data


def add_resource_origin(engine: Engine, origin: ResourceOrigin) -> None:
    with engine.begin() as conn:
        existing = conn.execute(
            select(resource_origins.c.id).where(
                resource_origins.c.resource_id == origin.resource_id,
                resource_origins.c.pagina_origen == origin.pagina_origen,
            )
        ).first()
        if existing is not None:
            return
        conn.execute(
            resource_origins.insert().values(
                resource_id=origin.resource_id,
                pagina_origen=origin.pagina_origen,
                texto_enlace=origin.texto_enlace,
                profundidad=origin.profundidad,
                fecha_descubrimiento=origin.fecha_descubrimiento,
            )
        )


def record_request_error(engine: Engine, error: RequestError) -> None:
    with engine.begin() as conn:
        conn.execute(
            request_errors.insert().values(
                url=error.url,
                dominio=error.dominio,
                codigo_http=error.codigo_http,
                tipo_error=error.tipo_error,
                mensaje=error.mensaje,
                intento=error.intento,
                fecha=error.fecha,
                crawl_run_id=error.crawl_run_id,
            )
        )


def record_duplicate_candidate(engine: Engine, dup: DuplicateCandidate) -> None:
    with engine.begin() as conn:
        existing = conn.execute(
            select(duplicate_candidates.c.id).where(
                duplicate_candidates.c.resource_id == dup.resource_id,
                duplicate_candidates.c.duplicate_of_resource_id == dup.duplicate_of_resource_id,
                duplicate_candidates.c.nivel == dup.nivel,
            )
        ).first()
        if existing is not None:
            return
        conn.execute(
            duplicate_candidates.insert().values(
                resource_id=dup.resource_id,
                duplicate_of_resource_id=dup.duplicate_of_resource_id,
                nivel=dup.nivel,
                detalle=dup.detalle,
                fecha=dup.fecha,
            )
        )
        conn.execute(
            resources.update().where(resources.c.id == dup.resource_id).values(posible_duplicado=True)
        )


def create_crawl_run(engine: Engine, run: CrawlRun) -> None:
    with engine.begin() as conn:
        conn.execute(
            crawl_runs.insert().values(
                id=run.id,
                fecha_inicio=run.fecha_inicio,
                fecha_fin=run.fecha_fin,
                seeds_ejecutadas=json.dumps(run.seeds_ejecutadas),
                max_depth_override=run.max_depth_override,
                total_recursos_nuevos=run.total_recursos_nuevos,
                total_recursos_actualizados=run.total_recursos_actualizados,
                total_errores=run.total_errores,
                estado=run.estado,
            )
        )


def finish_crawl_run(engine: Engine, run: CrawlRun) -> None:
    with engine.begin() as conn:
        conn.execute(
            crawl_runs.update()
            .where(crawl_runs.c.id == run.id)
            .values(
                fecha_fin=run.fecha_fin,
                total_recursos_nuevos=run.total_recursos_nuevos,
                total_recursos_actualizados=run.total_recursos_actualizados,
                total_errores=run.total_errores,
                estado=run.estado,
            )
        )


def fetch_all_resources(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(resources)).mappings().all()
        return [dict(row) for row in rows]


def fetch_seed_pages(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(seed_pages)).mappings().all()
        return [dict(row) for row in rows]


def fetch_request_errors(engine: Engine, crawl_run_id: str | None = None) -> list[dict]:
    with engine.connect() as conn:
        stmt = select(request_errors)
        if crawl_run_id:
            stmt = stmt.where(request_errors.c.crawl_run_id == crawl_run_id)
        rows = conn.execute(stmt).mappings().all()
        return [dict(row) for row in rows]


def fetch_duplicate_candidates(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(duplicate_candidates)).mappings().all()
        return [dict(row) for row in rows]


def fetch_resource_origins(engine: Engine, resource_ids: Iterable[str] | None = None) -> list[dict]:
    with engine.connect() as conn:
        stmt = select(resource_origins)
        if resource_ids is not None:
            stmt = stmt.where(resource_origins.c.resource_id.in_(list(resource_ids)))
        rows = conn.execute(stmt).mappings().all()
        return [dict(row) for row in rows]


def fetch_resource_by_id(engine: Engine, resource_id: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(resources).where(resources.c.id == resource_id)).mappings().first()
        return dict(row) if row else None


def fetch_resources_by_ids(engine: Engine, resource_ids: Iterable[str]) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(resources).where(resources.c.id.in_(list(resource_ids)))).mappings().all()
        return [dict(row) for row in rows]


def fetch_resources_by_priority(engine: Engine, priority: str) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(resources).where(resources.c.prioridad == priority)).mappings().all()
        return [dict(row) for row in rows]


def fetch_resources_by_category(engine: Engine, category: str) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(select(resources).where(resources.c.categoria == category)).mappings().all()
        return [dict(row) for row in rows]


def fetch_latest_crawl_run(engine: Engine) -> dict | None:
    with engine.connect() as conn:
        row = (
            conn.execute(select(crawl_runs).order_by(crawl_runs.c.fecha_inicio.desc()).limit(1))
            .mappings()
            .first()
        )
        return dict(row) if row else None


def update_resource_verification(
    engine: Engine,
    resource_id: str,
    *,
    estado_acceso: str,
    codigo_http: int | None,
    url_final: str | None,
    tamano_bytes: int | None,
    content_type: str | None,
    fecha_verificacion,
) -> None:
    with engine.begin() as conn:
        conn.execute(
            resources.update()
            .where(resources.c.id == resource_id)
            .values(
                estado_acceso=estado_acceso,
                codigo_http=codigo_http,
                url_final=url_final,
                tamano_bytes=tamano_bytes,
                content_type=content_type,
                fecha_verificacion=fecha_verificacion,
            )
        )
