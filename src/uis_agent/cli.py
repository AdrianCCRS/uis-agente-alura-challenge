"""Interfaz de linea de comandos (Typer) del agente RAG (Fase 1)."""

from __future__ import annotations

import logging

import typer
from rich.console import Console
from rich.table import Table

from uis_agent.settings import get_agent_settings

app = typer.Typer(
    name="uis-agent",
    help="Fase 1: agente RAG que responde preguntas sobre los documentos catalogados en Fase 0.",
    no_args_is_help=True,
)
console = Console()


def _configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@app.command()
def index(
    category: str = typer.Option(None, "--category", help="Indexar solo esta categoria (ej. reglamento)."),
    force: bool = typer.Option(False, "--force", help="Reindexar aunque el documento ya este indexado."),
) -> None:
    """Extrae texto (con OCR de respaldo), fragmenta e indexa los documentos
    descargados en Fase 0 dentro de la base vectorial Chroma (embeddings locales)."""
    from uis_agent import vectorstore
    from uis_catalog import database as catalog_database

    _configure_logging()
    settings = get_agent_settings()
    settings.ensure_dirs()

    engine = catalog_database.get_engine(settings.catalog_database_url)
    console.print(f"[bold]Indexando[/] documentos de {settings.downloads_dir} en {settings.vectorstore_dir}")
    summary = vectorstore.index_catalog(engine, settings, category=category, force=force)

    console.print(f"[green]Indexados:[/] {len(summary.indexed)} ({summary.total_chunks} fragmentos)")
    console.print(f"[yellow]Ya indexados (omitidos):[/] {len(summary.skipped_already_indexed)}")
    console.print(f"[red]Sin texto extraible (omitidos):[/] {len(summary.skipped_no_text)}")


@app.command()
def chat() -> None:
    """Abre un REPL en terminal para conversar con el agente."""
    from uis_agent.agent import build_agent

    _configure_logging()
    settings = get_agent_settings()
    settings.require_llm_credentials()

    console.print(f"[bold]Agente UIS[/] (proveedor: {settings.llm_provider}). Escribe 'salir' para terminar.")
    agent = build_agent(settings)

    while True:
        pregunta = typer.prompt("\nPregunta")
        if pregunta.strip().lower() in {"salir", "exit", "quit"}:
            break
        answer = agent.ask(pregunta)
        console.print(f"\n[bold cyan]Respuesta:[/] {answer.respuesta}")


@app.command()
def evaluate(
    questions_path: str = typer.Option(None, "--questions", help="Ruta a un JSON alterno de preguntas de prueba."),
) -> None:
    """Corre el set de preguntas de prueba contra el agente y guarda el reporte
    en data/eval/resultados.json."""
    from pathlib import Path

    from uis_agent.evaluate import run_evaluation

    _configure_logging()
    settings = get_agent_settings()
    settings.require_llm_credentials()

    path = Path(questions_path) if questions_path else None
    summary = run_evaluation(settings, questions_path=path)

    table = Table(title="Evaluacion del agente")
    table.add_column("Pregunta")
    table.add_column("Acierto")
    for r in summary.resultados:
        table.add_row(r.pregunta, "[green]si[/]" if r.acierto else "[red]no[/]")
    console.print(table)
    console.print(f"[bold]Tasa de acierto:[/] {summary.aciertos}/{summary.total} ({summary.tasa_acierto:.0%})")


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host"),
    port: int = typer.Option(8000, "--port"),
) -> None:
    """Levanta la API FastAPI del agente en http://host:port."""
    import uvicorn

    settings = get_agent_settings()
    settings.require_llm_credentials()
    uvicorn.run("uis_agent.api:app", host=host, port=port)


if __name__ == "__main__":
    app()
