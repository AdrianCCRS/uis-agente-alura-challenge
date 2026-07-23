"""Orquestacion del rastreo: semilla -> enlaces -> verificacion -> clasificacion -> SQLite.

Flujo por URL (ver README, seccion "Rastreo responsable"):

1. Filtrar por dominio autorizado / patrones excluidos / robots.txt.
2. Decidir si es candidata a "pagina" (se descarga completa para extraer
   enlaces) o "documento" (solo se verifica con HEAD/GET en streaming).
3. Clasificar tipo de recurso, categoria, prioridad y extraer metadatos.
4. Detectar posibles duplicados contra lo ya catalogado.
5. Guardar en SQLite (idempotente) y, si es una pagina dentro de la
   profundidad permitida, encolar sus enlaces con profundidad + 1.
"""

from __future__ import annotations

import logging
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlalchemy import Engine

from uis_catalog import database
from uis_catalog.classifier import assign_priority, guess_resource_type
from uis_catalog.deduplicator import find_duplicate_candidates
from uis_catalog.fetcher import Fetcher, FetchOutcome
from uis_catalog.metadata import extract_metadata, load_rules
from uis_catalog.models import (
    AccessStatus,
    DomainRules,
    RequestError,
    Resource,
    ResourceOrigin,
    ResourceType,
    SeedPage,
)
from uis_catalog.normalizer import domain_of, normalize_url, resource_id
from uis_catalog.parser import extract_links, extract_title, looks_like_js_only

logger = logging.getLogger(__name__)

_DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt", ".zip"}


def load_seed_pages(path: Path | str) -> list[SeedPage]:
    with Path(path).open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return [SeedPage(**entry) for entry in raw.get("seeds", [])]


def load_domain_rules(path: Path | str) -> DomainRules:
    with Path(path).open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return DomainRules(**raw)


class DomainAuthorizer:
    def __init__(self, rules: DomainRules) -> None:
        self._allowed = {d.lower() for d in rules.allowed}
        self._excluded_domains = {d.lower() for d in rules.excluded_domains}
        self._excluded_paths = [p.lower() for p in rules.excluded_path_patterns]

    def is_allowed(self, domain: str) -> bool:
        return domain.lower() in self._allowed

    def is_uis_family(self, domain: str) -> bool:
        domain = domain.lower()
        return domain == "uis.edu.co" or domain.endswith(".uis.edu.co")

    def is_explicitly_excluded(self, domain: str) -> bool:
        domain = domain.lower()
        return any(domain == d or domain.endswith(f".{d}") for d in self._excluded_domains)

    def is_excluded_path(self, url: str) -> bool:
        lowered = url.lower()
        return any(pattern in lowered for pattern in self._excluded_paths)


@dataclass
class CrawlStats:
    paginas_visitadas: int = 0
    recursos_nuevos: int = 0
    recursos_actualizados: int = 0
    errores: int = 0
    dominios_pendientes_aprobacion: set[str] = field(default_factory=set)
    dominios_pausados: set[str] = field(default_factory=set)


@dataclass
class _QueueItem:
    url: str
    depth: int
    origin: str | None
    link_text: str | None


class Crawler:
    def __init__(
        self,
        *,
        engine: Engine,
        fetcher: Fetcher,
        domain_rules: DomainRules,
        classification_rules_path: Path,
    ) -> None:
        self._engine = engine
        self._fetcher = fetcher
        self._authorizer = DomainAuthorizer(domain_rules)
        self._classification_rules_path = classification_rules_path
        self._classification_rules = load_rules(classification_rules_path)
        self._existing_resources = database.fetch_all_resources(engine)
        self._visited: set[str] = set()

    def crawl_seed(self, seed: SeedPage, *, crawl_run_id: str, max_depth_override: int | None = None) -> CrawlStats:
        stats = CrawlStats()
        max_depth = max_depth_override if max_depth_override is not None else seed.max_depth

        queue: deque[_QueueItem] = deque()
        queue.append(_QueueItem(url=seed.url, depth=0, origin=None, link_text=seed.name))

        while queue:
            item = queue.popleft()
            self._process_item(
                item, seed=seed, max_depth=max_depth, crawl_run_id=crawl_run_id, stats=stats, queue=queue
            )

        return stats

    def _process_item(
        self,
        item: _QueueItem,
        *,
        seed: SeedPage,
        max_depth: int,
        crawl_run_id: str,
        stats: CrawlStats,
        queue: deque[_QueueItem],
    ) -> None:
        normalized = normalize_url(item.url)
        if normalized in self._visited:
            return
        self._visited.add(normalized)

        domain = domain_of(item.url)

        if self._authorizer.is_explicitly_excluded(domain):
            return

        if self._authorizer.is_excluded_path(item.url):
            return

        if not self._authorizer.is_allowed(domain):
            if self._authorizer.is_uis_family(domain) and domain not in stats.dominios_pendientes_aprobacion:
                stats.dominios_pendientes_aprobacion.add(domain)
                self._record_error(
                    url=item.url,
                    domain=domain,
                    codigo_http=None,
                    tipo_error="dominio_pendiente_aprobacion",
                    mensaje="Subdominio de uis.edu.co no esta en allowed_domains.yaml; no se rastrea automaticamente.",
                    crawl_run_id=crawl_run_id,
                )
            return

        if self._fetcher.is_domain_paused(domain):
            stats.dominios_pausados.add(domain)
            return

        if not self._fetcher.robots_allows(item.url):
            self._record_error(
                url=item.url,
                domain=domain,
                codigo_http=None,
                tipo_error="robots_disallow",
                mensaje="robots.txt no permite el acceso a esta URL.",
                crawl_run_id=crawl_run_id,
            )
            return

        is_document_by_extension = Path(item.url.split("?")[0]).suffix.lower() in _DOCUMENT_EXTENSIONS

        if is_document_by_extension:
            outcome = self._fetcher.probe(item.url)
            title = item.link_text
            html_text = None
        else:
            outcome = self._fetcher.fetch_html(item.url)
            html_text = outcome.html_text
            title = extract_title(html_text) if html_text else item.link_text

        stats.paginas_visitadas += 1

        if outcome.access_status not in (AccessStatus.AVAILABLE, AccessStatus.REDIRECTED):
            stats.errores += 1
            self._record_error(
                url=item.url,
                domain=domain,
                codigo_http=outcome.status_code,
                tipo_error=outcome.access_status.value,
                mensaje=outcome.error_message,
                crawl_run_id=crawl_run_id,
            )

        resource = self._build_resource(item, outcome, title=title, seed=seed)
        is_new = database.upsert_resource(self._engine, resource)
        if is_new:
            stats.recursos_nuevos += 1
        else:
            stats.recursos_actualizados += 1

        duplicates = find_duplicate_candidates(resource, self._existing_resources)
        for dup in duplicates:
            database.record_duplicate_candidate(self._engine, dup)

        self._existing_resources = [r for r in self._existing_resources if r["id"] != resource.id]
        self._existing_resources.append(resource.model_dump())

        database.add_resource_origin(
            self._engine,
            ResourceOrigin(
                resource_id=resource.id,
                pagina_origen=item.origin or "(semilla)",
                texto_enlace=item.link_text,
                profundidad=item.depth,
            ),
        )

        if html_text and item.depth < max_depth and outcome.access_status in (
            AccessStatus.AVAILABLE,
            AccessStatus.REDIRECTED,
        ):
            links = extract_links(html_text, base_url=outcome.url_final or item.url)
            requires_browser = looks_like_js_only(html_text, links_found=len(links))
            if requires_browser:
                logger.info("Pagina probablemente depende de JavaScript: %s", item.url)
            for link in links:
                queue.append(
                    _QueueItem(url=link.url, depth=item.depth + 1, origin=item.url, link_text=link.text)
                )

    def _record_error(
        self,
        *,
        url: str,
        domain: str,
        codigo_http: int | None,
        tipo_error: str,
        mensaje: str | None,
        crawl_run_id: str,
    ) -> None:
        database.record_request_error(
            self._engine,
            RequestError(
                url=url,
                dominio=domain,
                codigo_http=codigo_http,
                tipo_error=tipo_error,
                mensaje=mensaje,
                crawl_run_id=crawl_run_id,
            ),
        )

    def _build_resource(
        self, item: _QueueItem, outcome: FetchOutcome, *, title: str | None, seed: SeedPage
    ) -> Resource:
        url_final = outcome.url_final or item.url
        resource_type = guess_resource_type(
            url_final=url_final,
            content_type=outcome.content_type,
            content_disposition=outcome.content_disposition,
            initial_bytes=outcome.initial_bytes,
        )

        meta_text = " ".join(filter(None, [item.link_text, title, item.url]))
        metadata = extract_metadata(meta_text, self._classification_rules_path)

        priority = assign_priority(
            categoria=metadata.categoria, titulo=title, url=item.url, rules=self._classification_rules
        )

        normalized = normalize_url(item.url)
        nombre_archivo = _filename_from(outcome, url_final)

        estado_acceso = outcome.access_status
        observaciones = outcome.error_message
        expected_extension = Path(item.url.split("?")[0]).suffix.lower()
        if (
            estado_acceso == AccessStatus.AVAILABLE
            and expected_extension in _DOCUMENT_EXTENSIONS
            and resource_type == "html"
        ):
            # La URL promete un documento (.pdf/.docx/...) pero el servidor
            # respondio HTML con 200 (tipico de un enlace roto / soft-404).
            estado_acceso = AccessStatus.INVALID_CONTENT
            observaciones = observaciones or (
                "La URL sugiere un documento, pero el servidor devolvio HTML (posible enlace roto)."
            )

        # Solo se pide revision manual cuando SI es un documento (PDF/Office)
        # sin tipo de acto identificado. Las paginas HTML sin patron
        # reconocido (menus, indices, paginas informativas) quedan como
        # 'otro' sin marcar revision: no son actos administrativos a clasificar.
        requiere_revision_manual = metadata.requiere_revision_manual and resource_type != "html"

        return Resource(
            id=resource_id(normalized),
            titulo=title,
            url=item.url,
            url_normalizada=normalized,
            url_final=url_final,
            pagina_origen=item.origin,
            dominio=domain_of(item.url),
            tipo_recurso=ResourceType(resource_type),
            content_type=outcome.content_type,
            categoria=metadata.categoria,
            subcategoria=metadata.subcategoria,
            organismo_emisor=metadata.organismo_emisor,
            tipo_documento=metadata.tipo_documento,
            numero_documento=metadata.numero_documento,
            anio=metadata.anio,
            fecha_documento=metadata.fecha_documento,
            sede=metadata.sede,
            poblacion=metadata.poblacion,
            prioridad=priority,
            estado_acceso=estado_acceso,
            codigo_http=outcome.status_code,
            profundidad=item.depth,
            tamano_bytes=outcome.content_length,
            nombre_archivo=nombre_archivo,
            fecha_verificacion=outcome.fetched_at,
            requiere_revision_manual=requiere_revision_manual,
            observaciones=observaciones,
        )


def _filename_from(outcome: FetchOutcome, url_final: str) -> str | None:
    if outcome.content_disposition and "filename=" in outcome.content_disposition.lower():
        part = outcome.content_disposition.split("=", 1)[1].strip().strip('"; ')
        if part:
            return part
    name = Path(url_final.split("?")[0]).name
    return name or None


def new_crawl_run_id() -> str:
    return uuid.uuid4().hex


def now_utc() -> datetime:
    return datetime.now(UTC)
