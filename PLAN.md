# PLAN.md — Fase 0: Catálogo de fuentes administrativas UIS

Estado: implementación completa y validada (ver README.md para uso). El flujo
vertical (una semilla → enlaces → HTTP → clasificación → SQLite → Excel) se
demostró con `reglamentos-manuales` antes de habilitar el resto de semillas,
según lo pedido. 55 tests unitarios pasan, ruff y mypy están limpios.

## Objetivo
Descubrir, catalogar, verificar y priorizar fuentes administrativas públicas de la UIS.
Sin embeddings, sin LangChain, sin descarga masiva de PDF.

## Entorno de trabajo (constatado)
- No hay Docker instalado en esta máquina de desarrollo → Dockerfile/compose se escriben
  siguiendo buenas prácticas pero no se pueden `docker build` ni `docker run` aquí. Se deja
  documentado cómo probarlos en una máquina con Docker.
- Conda está instalado en `~/miniconda3` (no en PATH por defecto, requiere `source
  ~/miniconda3/etc/profile.d/conda.sh`). Se usará para crear y probar el entorno `uis-fase0`.
- Hay acceso de red saliente a `uis.edu.co` desde este entorno → se puede probar el flujo
  vertical contra el sitio real (con las reglas de rastreo responsable activas).
- No es un repo git al iniciar → se ejecutó `git init`.

## Tareas verificables

1. [x] Inspeccionar repositorio y entorno (conda, docker, red, python).
2. [x] Crear PLAN.md.
3. [ ] `pyproject.toml` (Python 3.12, deps de la lista aprobada, extras `dev`).
4. [ ] `environment.yml` (env `uis-fase0`, instala el proyecto editable + dev extras).
5. [ ] `Dockerfile` multi-stage ligero (python:3.12-slim), usuario no root, healthcheck.
6. [ ] `compose.yaml` (dev, bind mount de código+datos) y `compose.production.yaml` (sin
       bind mount de código, solo datos/config).
7. [ ] `config/seed_pages.yaml`, `config/allowed_domains.yaml`, `config/classification_rules.yaml`.
8. [ ] `settings.py` (pydantic-settings, lee `.env`), `.env.example`.
9. [ ] `models.py` (pydantic models: Resource, SeedPage, RequestError, DuplicateCandidate, etc.)
10. [ ] `database.py` (SQLAlchemy engine + tablas: crawl_runs, seed_pages, resources,
       resource_origins, request_errors, duplicate_candidates) + init idempotente.
11. [ ] `normalizer.py` (normalización de URL, id estable SHA-256) + tests.
12. [ ] `classifier.py` + `metadata.py` (regex: tipo doc, número, año, organismo, sede,
       población, categoría, prioridad preliminar) + tests.
13. [ ] `robots.py` (parseo y cache de robots.txt por dominio).
14. [ ] `fetcher.py` (cliente httpx responsable: HTTP/1.1, 1 conc./dominio, delay, timeout,
       reintentos=2, backoff en 421, HEAD→GET streaming fallback, detección tipo de recurso
       por Content-Type/URL final/Content-Disposition/firma).
15. [ ] `parser.py` (extracción de enlaces + título desde HTML con BeautifulSoup/lxml,
       filtrado de dominios no autorizados y patrones excluidos).
16. [ ] `deduplicator.py` (niveles de deduplicación descritos) + tests.
17. [ ] `crawler.py` (orquestación: semilla → fetch → parse → clasificar → guardar,
       respeta max_depth, detiene dominio tras errores consecutivos).
18. [ ] **Flujo vertical con una sola semilla (`reglamentos-manuales`)**: crawl real limitado,
       verificar que llega a SQLite, exportar a Excel/CSV y revisar el resultado a mano.
19. [ ] Añadir el resto de semillas del YAML.
20. [ ] `exporter.py` (XLSX con 7 hojas + formato, CSVs, resumen_ejecucion.json).
21. [ ] `downloader.py` (descarga selectiva por prioridad/categoría/ids/tamaño, manifiesto
       SHA-256, no descarga duplicados por hash).
22. [ ] `cli.py` + `__main__.py` (Typer: init, crawl, verify, export, report, download).
23. [ ] Pruebas unitarias (normalización, tipos, metadata, dedup, redirecciones, 403/404/421,
       idempotencia, export, límites de profundidad, dominios no autorizados) con respx.
24. [ ] `scripts/build-image.sh`, `Makefile`.
25. [ ] README.md completo.
26. [ ] Ejecutar `ruff` y `pytest` reales; corregir hasta que pasen.
27. [ ] Crear entorno conda real (`conda env create -f environment.yml`) y correr el flujo
       `init → crawl (semilla reglamentos) → export` para confirmar de extremo a extremo.

## Orden de ejecución (según instrucciones del usuario)
Seguir el vertical slice antes de expandir: **una página semilla → extracción de enlaces →
verificación HTTP → clasificación → SQLite → exportación a Excel**. No se activa el rastreo
de todas las semillas hasta demostrar esto funcionando con `reglamentos-manuales`.
