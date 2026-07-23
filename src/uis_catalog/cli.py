"""Interfaz de linea de comandos (Typer) del catalogo de fuentes UIS."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import typer
from rich.console import Console
from rich.table import Table

from uis_catalog import crawler as crawler_mod
from uis_catalog import database, downloader, exporter
from uis_catalog.fetcher import Fetcher
from uis_catalog.models import AccessStatus, CrawlRun, RequestError
from uis_catalog.normalizer import strip_accents
from uis_catalog.settings import get_settings

app = typer.Typer(
    name="uis-catalog",
    help="Fase 0: descubrimiento, catalogacion y verificacion de fuentes administrativas de la UIS.",
    no_args_is_help=True,
)
console = Console()


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


@app.command()
def init() -> None:
    """Crea la base de datos SQLite, las carpetas de datos y registra las paginas semilla."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    settings.ensure_data_dirs()

    engine = database.get_engine(settings.database_url)
    database.init_db(engine)
    console.print(f"[green]Base de datos lista en[/] {settings.database_url}")

    seeds = crawler_mod.load_seed_pages(settings.seed_pages_path)
    for seed in seeds:
        database.upsert_seed_page(engine, seed)
    console.print(f"[green]{len(seeds)} paginas semilla registradas[/] desde {settings.seed_pages_path}")

    table = Table(title="Paginas semilla configuradas")
    table.add_column("Slug")
    table.add_column("Nombre")
    table.add_column("Prioridad")
    table.add_column("Profundidad")
    table.add_column("Activa")
    for seed in seeds:
        table.add_row(seed.slug, seed.name, seed.priority.value, str(seed.max_depth), "si" if seed.enabled else "no")
    console.print(table)


@app.command()
def crawl(
    seed: list[str] = typer.Option(
        None, "--seed", help="Rastrear solo semillas cuyo slug o nombre contenga este texto. Repetible."
    ),
    max_depth: int = typer.Option(
        None, "--max-depth", help="Sobrescribe la profundidad maxima configurada para cada semilla."
    ),
) -> None:
    """Rastrea las paginas semilla configuradas: extrae enlaces, verifica HTTP,
    clasifica y guarda en SQLite. No descarga PDF ni sale de los dominios autorizados."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    settings.ensure_data_dirs()

    engine = database.get_engine(settings.database_url)
    database.init_db(engine)

    all_seeds = crawler_mod.load_seed_pages(settings.seed_pages_path)
    for seed_page in all_seeds:
        database.upsert_seed_page(engine, seed_page)

    active_seeds = [s for s in all_seeds if s.enabled]
    if seed:
        wanted = [strip_accents(s) for s in seed]
        active_seeds = [
            s
            for s in active_seeds
            if any(w in strip_accents(s.slug) or w in strip_accents(s.name) for w in wanted)
        ]
        if not active_seeds:
            console.print(f"[red]Ninguna semilla coincide con --seed {seed}[/]")
            raise typer.Exit(code=1)

    domain_rules = crawler_mod.load_domain_rules(settings.allowed_domains_path)

    run_id = crawler_mod.new_crawl_run_id()
    run = CrawlRun(id=run_id, seeds_ejecutadas=[s.slug for s in active_seeds], max_depth_override=max_depth)
    database.create_crawl_run(engine, run)

    console.print(f"[bold]Iniciando crawl[/] {run_id} — {len(active_seeds)} semilla(s)")

    with Fetcher(
        user_agent=settings.user_agent,
        timeout=settings.request_timeout_seconds,
        max_retries=settings.max_retries,
        delay_seconds=settings.request_delay_seconds,
        max_consecutive_errors=settings.max_consecutive_errors,
        http2=settings.http2,
        respect_robots_txt=settings.respect_robots_txt,
        max_probe_bytes=settings.max_probe_bytes,
    ) as fetcher:
        engine_crawler = crawler_mod.Crawler(
            engine=engine,
            fetcher=fetcher,
            domain_rules=domain_rules,
            classification_rules_path=settings.classification_rules_path,
        )

        total_new = total_updated = total_errors = 0
        for seed_page in active_seeds:
            console.print(f"  -> [cyan]{seed_page.slug}[/] ({seed_page.url})")
            stats = engine_crawler.crawl_seed(seed_page, crawl_run_id=run_id, max_depth_override=max_depth)
            database.mark_seed_crawled(engine, seed_page.slug, crawl_run_id=run_id, when=datetime.now(UTC))
            total_new += stats.recursos_nuevos
            total_updated += stats.recursos_actualizados
            total_errors += stats.errores
            console.print(
                f"     paginas visitadas: {stats.paginas_visitadas} | nuevos: {stats.recursos_nuevos} | "
                f"actualizados: {stats.recursos_actualizados} | errores: {stats.errores}"
            )
            if stats.dominios_pendientes_aprobacion:
                pendientes = sorted(stats.dominios_pendientes_aprobacion)
                console.print(f"     [yellow]dominios pendientes de aprobacion:[/] {pendientes}")
            if stats.dominios_pausados:
                pausados = sorted(stats.dominios_pausados)
                console.print(f"     [red]dominios pausados por errores consecutivos:[/] {pausados}")

    run.fecha_fin = datetime.now(UTC)
    run.total_recursos_nuevos = total_new
    run.total_recursos_actualizados = total_updated
    run.total_errores = total_errors
    run.estado = "completado"
    database.finish_crawl_run(engine, run)

    console.print(
        f"[bold green]Crawl completado[/] — nuevos: {total_new}, actualizados: {total_updated}, errores: {total_errors}"
    )
    console.print("Ejecuta [bold]uis-catalog export[/] para generar los archivos de salida.")


@app.command()
def verify(
    domain: str = typer.Option(None, "--domain", help="Solo re-verificar recursos de este dominio."),
) -> None:
    """Vuelve a comprobar el estado HTTP de los recursos ya catalogados (sin descubrir enlaces nuevos)."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    engine = database.get_engine(settings.database_url)

    resources = database.fetch_all_resources(engine)
    if domain:
        resources = [r for r in resources if r["dominio"] == domain]

    console.print(f"Verificando {len(resources)} recurso(s)...")

    checked = 0
    with Fetcher(
        user_agent=settings.user_agent,
        timeout=settings.request_timeout_seconds,
        max_retries=settings.max_retries,
        delay_seconds=settings.request_delay_seconds,
        max_consecutive_errors=settings.max_consecutive_errors,
        http2=settings.http2,
        respect_robots_txt=settings.respect_robots_txt,
        max_probe_bytes=settings.max_probe_bytes,
    ) as fetcher:
        for resource in resources:
            if fetcher.is_domain_paused(resource["dominio"]):
                continue
            outcome = fetcher.probe(resource["url"])
            database.update_resource_verification(
                engine,
                resource["id"],
                estado_acceso=outcome.access_status.value,
                codigo_http=outcome.status_code,
                url_final=outcome.url_final or resource.get("url_final"),
                tamano_bytes=outcome.content_length or resource.get("tamano_bytes"),
                content_type=outcome.content_type or resource.get("content_type"),
                fecha_verificacion=outcome.fetched_at,
            )
            if outcome.access_status not in (AccessStatus.AVAILABLE, AccessStatus.REDIRECTED):
                database.record_request_error(
                    engine,
                    RequestError(
                        url=resource["url"],
                        dominio=resource["dominio"],
                        codigo_http=outcome.status_code,
                        tipo_error=outcome.access_status.value,
                        mensaje=outcome.error_message,
                    ),
                )
            checked += 1

    console.print(f"[green]Verificacion completada[/] — {checked} recurso(s) actualizados.")


@app.command()
def export() -> None:
    """Genera catalogo_fuentes_uis.xlsx/.csv, paginas_semilla.csv, enlaces_bloqueados.csv,
    posibles_duplicados.csv y resumen_ejecucion.json en data/exports/."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    settings.ensure_data_dirs()
    engine = database.get_engine(settings.database_url)

    latest_run = database.fetch_latest_crawl_run(engine)
    summary = exporter.export_all(engine, exports_dir=settings.exports_dir, crawl_run=latest_run)

    console.print(f"[green]Exportacion completada[/] en {settings.exports_dir}")
    console.print(f"Total de recursos: {summary['total_recursos']}")


@app.command()
def report() -> None:
    """Muestra un resumen del catalogo en la terminal (sin generar archivos)."""
    settings = get_settings()
    engine = database.get_engine(settings.database_url)
    summary = exporter.build_summary(engine)

    table = Table(title="Resumen del catalogo UIS")
    table.add_column("Indicador")
    table.add_column("Valor")
    for key, value in summary.items():
        table.add_row(key, str(value))
    console.print(table)


@app.command()
def download(
    priority: str = typer.Option(
        None, "--priority", help="Descargar solo recursos con esta prioridad (high/medium/low)."
    ),
    category: str = typer.Option(None, "--category", help="Descargar solo recursos de esta categoria."),
    ids: list[str] = typer.Option(
        None,
        "--ids",
        help="Descargar recursos por id (o prefijo de id). Repite --ids por cada uno "
        "(--ids ABC --ids DEF) o separalos por comas (--ids ABC,DEF).",
    ),
    max_size_mb: float = typer.Option(None, "--max-size-mb", help="Omitir recursos mayores a este tamano en MB."),
) -> None:
    """Descarga selectiva de documentos ya catalogados. Nunca se ejecuta automaticamente
    durante `crawl`. Guarda en data/downloads/<categoria>/<anio>/ y genera un manifiesto SHA-256."""
    settings = get_settings()
    _configure_logging(settings.log_level)
    settings.ensure_data_dirs()
    engine = database.get_engine(settings.database_url)

    if not any([priority, category, ids, max_size_mb]):
        console.print("[red]Especifica al menos un filtro: --priority, --category, --ids o --max-size-mb[/]")
        raise typer.Exit(code=1)

    resolved_ids: list[str] | None = None
    if ids:
        resolved_ids = [piece.strip() for item in ids for piece in item.split(",") if piece.strip()]

    summary = downloader.download_selected(
        engine,
        downloads_dir=settings.downloads_dir,
        user_agent=settings.user_agent,
        timeout=settings.request_timeout_seconds,
        delay_seconds=settings.request_delay_seconds,
        priority=priority,
        category=category,
        ids=resolved_ids,
        max_size_mb=max_size_mb,
    )

    table = Table(title="Descarga selectiva")
    table.add_column("Estado")
    table.add_column("Cantidad")
    from collections import Counter

    counts = Counter(r.status for r in summary.results)
    for status, count in counts.items():
        table.add_row(status, str(count))
    console.print(table)
    console.print(f"[green]Descargados: {summary.downloaded}[/] | Omitidos: {summary.skipped}")


if __name__ == "__main__":
    app()
