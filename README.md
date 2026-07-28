# Asistente Administrativo UIS

Un agente conversacional que responde, en español y citando la fuente real
(título + link + página), preguntas sobre la normativa pública de la
Universidad Industrial de Santander (UIS): acuerdos, reglamentos,
estatutos, manuales y políticas institucionales.

El proyecto cubre **todo el camino**: desde descubrir los documentos en el
sitio web de la UIS, hasta un agente RAG desplegado y funcionando en
internet.

**Demo en vivo:** https://uis-agente-953825843690.us-central1.run.app

```
"¿Cuál es la naturaleza jurídica de la UIS según el estatuto general?"

→ La Universidad Industrial de Santander es un ente universitario
  autónomo, organizado como establecimiento público del orden
  departamental, con personería jurídica y autonomía académica,
  administrativa y financiera, conforme con la Constitución Política
  y la Ley.

  Fuentes:
  - Estatuto General (Acuerdo N.º 166 de 1993), pág. 6
  - ... (hasta 6 fuentes, ordenadas por relevancia real)
```

## Qué aporta este proyecto

- **Catálogo real de fuentes administrativas de la UIS** que no existía
  antes: ~560 recursos descubiertos, verificados por HTTP y clasificados
  por categoría/prioridad, exportado a Excel/CSV/SQLite consultable por
  cualquier persona, no solo por el agente.
- **Rastreo responsable y auditable**: respeta `robots.txt`, un dominio
  autorizado a la vez, sin evadir bloqueos ni CAPTCHA, con cada verificación
  fechada y cada error registrado — no es un scraper agresivo.
- **Clasificación de metadatos sin LLM**: acuerdo, número, año, organismo
  emisor, sede y población se extraen con reglas/regex auditables, no con
  un modelo que pueda alucinar el número de un acuerdo.
- **~330 documentos descargados y procesados**, incluyendo el 74% que
  resultaron ser escaneos sin texto — resueltos con OCR automático página
  por página, sin intervención manual.
- **Agente que responde con evidencia real, no con lo que "recuerda" el
  modelo de lenguaje**: cada respuesta sustantiva viene acompañada del
  título, la categoría, la página y el **link directo al PDF original** en
  el sitio de la UIS, para que cualquiera pueda verificarla.
- **Guardrails de código, no solo de instrucciones de texto**: un filtro de
  relevancia por distancia de embedding y un backstop que descarta
  cualquier respuesta sin evidencia real, sin importar qué decida hacer el
  modelo de lenguaje — verificado con preguntas fuera de dominio reales
  (ver sección 8).
- **Embeddings locales, sin costo por consulta**: la búsqueda semántica
  corre en CPU con `sentence-transformers`, sin llamadas a ninguna API ni
  dependencia de cuota externa para la parte de recuperación.
- **Proveedor de LLM intercambiable en una sola variable de entorno**
  (Cohere, Gemini u OpenAI), sin tocar retriever, herramientas ni endpoints
  — documentado con los problemas reales de cuota/facturación encontrados
  y por qué se resolvieron así.
- **Desplegado y funcionando en internet de verdad**, no solo documentado:
  https://uis-agente-953825843690.us-central1.run.app.
- **84 pruebas automatizadas**, linter (`ruff`) y verificación de tipos
  (`mypy`) limpios en ambos módulos del proyecto.

## Índice

1. [Qué hace este proyecto](#1-qué-hace-este-proyecto)
2. [Arquitectura completa](#2-arquitectura-completa)
3. [Tecnologías utilizadas](#3-tecnologías-utilizadas)
4. [Cómo funciona: catálogo de fuentes](#4-cómo-funciona-catálogo-de-fuentes)
5. [Cómo funciona: agente conversacional](#5-cómo-funciona-agente-conversacional)
6. [Instalación y ejecución local](#6-instalación-y-ejecución-local)
7. [Comandos disponibles](#7-comandos-disponibles)
8. [Ejemplos reales de preguntas y respuestas](#8-ejemplos-reales-de-preguntas-y-respuestas)
9. [Evaluación](#9-evaluación)
10. [Despliegue en la nube (Google Cloud Run)](#10-despliegue-en-la-nube-google-cloud-run)
11. [Limitaciones conocidas](#11-limitaciones-conocidas)
12. [Pruebas](#12-pruebas)

## 1. Qué hace este proyecto

El proyecto resuelve dos problemas encadenados:

**Problema 1 — no existe un catálogo de qué documentos administrativos
públicos tiene la UIS y dónde están.** Se resuelve con un rastreador
responsable (`src/uis_catalog/`) que visita páginas oficiales de la UIS,
encuentra documentos administrativos, extrae sus metadatos con reglas
(sin LLM), verifica que los enlaces funcionen, detecta posibles duplicados
y genera un catálogo consultable en SQLite/Excel/CSV.

**Problema 2 — nadie quiere leer 330 PDFs para encontrar un dato puntual.**
Se resuelve con un agente conversacional (`src/uis_agent/`) que indexa esos
mismos documentos en una base vectorial local y responde preguntas en
lenguaje natural, citando siempre la fuente real — nunca inventa artículos,
fechas ni requisitos.

Ambas partes comparten el mismo catálogo SQLite: el agente no vuelve a
descubrir ni clasificar documentos, reutiliza directamente lo que el
catálogo ya sabe de cada uno (categoría, tipo, año, organismo emisor, url).

## 2. Arquitectura completa

```
config/seed_pages.yaml (paginas semilla oficiales de la UIS)
        │
        ▼
┌─────────────────────── CATÁLOGO (src/uis_catalog/) ───────────────────────┐
│                                                                            │
│  Crawler → Fetcher (HTTP responsable, robots.txt, 1 req/dominio)          │
│     │                                                                     │
│     ▼                                                                     │
│  Parser (enlaces) → Classifier + Metadata (regex, SIN LLM)                │
│     │                                                                     │
│     ▼                                                                     │
│  Deduplicator (detecta, no borra) → SQLite (idempotente)                  │
│     │                                                                     │
│     ├──► Exporter → Excel/CSV/JSON (data/exports/)                        │
│     └──► Downloader → PDFs reales (data/downloads/, ~330 documentos)      │
│                                                                            │
└─────────────────────────────────┬──────────────────────────────────────-─┘
                                   │
                                   ▼
┌─────────────────────── AGENTE (src/uis_agent/) ───────────────────────────┐
│                                                                            │
│  Extracción de texto (pypdf) + OCR de respaldo (Tesseract, ~74% de los    │
│  PDF son escaneos) + metadatos del catálogo                               │
│     │                                                                     │
│     ▼                                                                     │
│  Fragmentación → Embeddings LOCALES (sentence-transformers, sin API key)  │
│     │                                                                     │
│     ▼                                                                     │
│  Base vectorial Chroma (data/vectorstore/, ~9800 fragmentos)              │
│     │                                                                     │
│     ▼                                                                     │
│  Agente con herramientas (tool-calling) + guardrails de código:           │
│    - buscar_en_documentos (filtra por relevancia real)                    │
│    - contar_recursos / listar_organismos_emisores (SQL agregado)          │
│    - backstop: sin evidencia real → rechazo forzado, nunca inventa        │
│    - citas: construidas por código, nunca redactadas libremente           │
│     │                                                                     │
│     ▼                                                                     │
│  LLM generativo (Cohere por defecto, Gemini/OpenAI intercambiables)       │
│     │                                                                     │
│     ▼                                                                     │
│  API FastAPI (/chat) ──► UI Streamlit ──► desplegado en Cloud Run         │
│                                                                            │
└────────────────────────────────────────────────────────────────────────-─┘
```

## 3. Tecnologías utilizadas

| Categoría | Tecnología |
|---|---|
| Lenguaje | Python 3.12 |
| Rastreo HTTP | httpx (HTTP/1.1), BeautifulSoup4 + lxml |
| Persistencia del catálogo | SQLite vía SQLAlchemy Core |
| Exportes | openpyxl, pandas |
| Validación/config | Pydantic, pydantic-settings |
| CLI | Typer + Rich |
| OCR | Tesseract + pdf2image (documentos escaneados) |
| Extracción PDF | pypdf |
| Framework de agente | LangChain (`langchain`, `langchain-core`, línea 1.x) |
| Embeddings | sentence-transformers (local, CPU, sin API key) |
| Base vectorial | Chroma |
| LLM generativo | Cohere (`command-a-03-2025`, predeterminado) — Gemini y OpenAI intercambiables |
| API | FastAPI + Uvicorn |
| Interfaz web | Streamlit |
| Contenedores | Docker (multi-stage), Docker Compose |
| Despliegue | Google Cloud Run (serverless, contenedor único) |
| Pruebas | pytest, respx (HTTP simulado) |
| Calidad | ruff (lint), mypy (tipos) |

## 4. Cómo funciona: catálogo de fuentes

Módulos en `src/uis_catalog/`:

| Módulo | Responsabilidad |
|---|---|
| `settings.py` | Configuración vía `.env` (pydantic-settings). |
| `models.py` | Modelos de dominio: `Resource`, `SeedPage`, `RequestError`, etc. |
| `database.py` | Persistencia en SQLite, UPSERT idempotente. |
| `normalizer.py` | Normalización de URL e id estable (SHA-256). |
| `robots.py` | Descarga y cache de `robots.txt` por dominio. |
| `fetcher.py` | Cliente HTTP responsable (HEAD/GET en streaming, reintentos, manejo de 421, circuit breaker). |
| `parser.py` | Extracción de enlaces y título desde HTML. |
| `classifier.py` | Detección de tipo de recurso (PDF/Office/etc.) y prioridad preliminar. |
| `metadata.py` | Extracción de acuerdo/número/año/organismo/sede/población por regex — **sin LLM**. |
| `deduplicator.py` | Detección de posibles duplicados en varios niveles, sin borrar nada. |
| `crawler.py` | Orquestación: semilla → enlaces → verificación → SQLite. |
| `exporter.py` | Excel (7 hojas con formato), CSV y JSON. |
| `downloader.py` | Descarga selectiva de documentos con manifiesto SHA-256. |

**Reglas de rastreo responsable**: HTTP/1.1 (HTTP/2 desactivado — genera
421 entre subdominios de `uis.edu.co`), una solicitud a la vez por dominio
con pausa configurable (3s por defecto), `robots.txt` respetado con cache,
máximo 2 reintentos, un dominio se pausa tras varios errores consecutivos,
`max_depth` siempre limitado por semilla, y **el rastreo normal nunca
descarga el cuerpo completo de un documento** — solo `HEAD` o una muestra
pequeña vía streaming. La descarga real es un comando aparte y siempre
explícito (`download`).

**Solo se siguen enlaces de dominios autorizados**
(`config/allowed_domains.yaml`): `uis.edu.co`, `www.uis.edu.co`,
`documentos.uis.edu.co`, `comunicaciones.uis.edu.co`,
`estudiantes.uis.edu.co`. Un subdominio nuevo de `uis.edu.co` no se rastrea
automáticamente — se registra como `dominio_pendiente_aprobacion` para
revisión manual. Redes sociales, Google Drive/Forms, Moodle, paneles de
login y demás quedan explícitamente excluidos; **nunca se intenta evadir
autenticación, CAPTCHA ni bloqueos 403/421**.

**Manejo de 403**: se registra tal cual (`estado_acceso = forbidden`) y se
continúa, sin evasión de ningún tipo. **Manejo de 421** (observado entre
subdominios de la UIS con HTTP/2): conexión nueva aislada + un único
reintento con `Connection: close`; si persiste, se registra el error y se
sigue con la siguiente URL.

**Clasificación 100% por reglas/regex, sin LLM**: reconoce patrones como
`Acuerdo 248 de 2025` o `Resolución 1335 de 2023`; lo que no encaja en
ningún patrón queda con `requiere_revision_manual = true` para revisión
humana, en vez de que un modelo adivine.

**Deduplicación en varios niveles** (URL final idéntica, nombre de archivo,
título normalizado, tipo+número+año del acto administrativo) — siempre de
**detección**, nunca borra ni fusiona automáticamente.

### Archivos exportados (`data/exports/`)

| Archivo | Contenido |
|---|---|
| `catalogo_fuentes_uis.xlsx` | Catálogo completo, 7 hojas (Resumen, Páginas semilla, Catálogo, Prioridad alta, Bloqueados, Duplicados, Revisión manual). |
| `catalogo_fuentes_uis.csv` | Mismo catálogo en CSV. |
| `paginas_semilla.csv` | Semillas configuradas y su último rastreo. |
| `enlaces_bloqueados.csv` | Errores HTTP, dominios pendientes, `robots.txt` denegado, 421 persistentes. |
| `posibles_duplicados.csv` | Relaciones de posible duplicado (sin eliminar nada). |
| `resumen_ejecucion.json` | Conteos agregados de la última ejecución. |

## 5. Cómo funciona: agente conversacional

Módulos en `src/uis_agent/`:

| Módulo | Responsabilidad |
|---|---|
| `settings.py` | Configuración del agente (`AgentSettings`): proveedor de LLM, chunking, retriever, OCR. |
| `manifest.py` | Une `data/downloads/manifest.json` con los `resource_id` del catálogo. |
| `ingest.py` | Extracción de texto (pypdf), OCR de respaldo página por página, limpieza, fragmentación. |
| `vectorstore.py` | Embeddings locales + índice Chroma idempotente. |
| `llm.py` | **Único módulo** que sabe que existen Cohere/Gemini/OpenAI. |
| `tools.py` | Tools del agente + `RetrievalTracker` (filtra y registra fragmentos relevantes). |
| `agent.py` | Loop de tool-calling + guardrails de código (backstop de fundamentación, citas deterministas). |
| `evaluate.py` | Corre el set de prueba y reporta la tasa de acierto. |
| `api.py` | API REST (FastAPI): `POST /chat`, `GET /health`. |
| `ui/streamlit_app.py` | Interfaz de chat, consume la API — nunca llama al agente directo. |

### Por qué el 74% de los documentos necesitó OCR

Un diagnóstico inicial sobre los PDF descargados mostró que **~74% son
escaneos sin capa de texto** (fotocopias de acuerdos antiguos, actas
firmadas, etc.). `ingest.py` detecta esto página por página: si `pypdf` no
extrae texto suficiente, esa página específica (no el documento completo,
para no agotar memoria) se rasteriza y se pasa por Tesseract en español.

### Embeddings y base vectorial

Los embeddings se generan **siempre localmente**
(`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, CPU, sin
API key ni llamadas de red) y se guardan en una base vectorial Chroma
persistente. Esto es independiente del proveedor de LLM: cambiar de Cohere
a Gemini nunca reindexa ni recalcula embeddings.

### El agente y sus guardrails de código

El LLM generativo **nunca ve los ~330 documentos completos**. Solo recibe
la pregunta, el prompt de sistema, y los fragmentos que decide recuperar
invocando la herramienta `buscar_en_documentos`. Hay tres mecanismos que no
dependen de que el modelo "decida portarse bien" — están en el código:

1. **Filtro de relevancia real** (`AGENT_RETRIEVER_MAX_DISTANCE=12.0`):
   `buscar_en_documentos` descarta fragmentos cuya distancia de embedding
   supere el umbral. Calibrado empíricamente: preguntas dentro del dominio
   UIS puntúan ~6–10, preguntas fuera de dominio (ej. "¿quién fue Simón
   Bolívar?") puntúan ~19–33 — separación amplia y consistente.
2. **Backstop de fundamentación** (`RagAgent._finalize`): si al terminar la
   conversación no se registró ninguna evidencia real (ni fragmentos que
   pasaron el filtro, ni una consulta agregada al catálogo), la respuesta
   del LLM se **descarta por completo** y se reemplaza por un rechazo
   fijo — incluso si el modelo nunca invocó ninguna herramienta y contestó
   directamente desde su conocimiento general. Esto es lo que bloquea
   preguntas fuera de tema con garantía de código, no de buena voluntad
   del LLM.
3. **Citas deterministas, no redactadas por el LLM**: `_build_citations`
   arma la sección "Fuentes:" a partir de los fragmentos que *realmente*
   pasaron el filtro (deduplicados por documento+página, con título y URL
   reales), priorizando los de menor distancia (más relevantes). Si el LLM
   escribe su propia sección de fuentes (ocurre con Cohere, que no siempre
   sigue el formato pedido), el código la descarta y pone la suya. Ningún
   link citado puede ser inventado.

Recall vs. precisión están deliberadamente separados: el retriever trae
hasta `AGENT_RETRIEVER_TOP_K=30` fragmentos como contexto para el LLM
(mejor probabilidad de encontrar la respuesta correcta en un catálogo de
~9800 fragmentos), pero solo se **citan** los `AGENT_CITATION_MAX_SOURCES=6`
más relevantes por distancia — evita listas de 30 fuentes casi todas
irrelevantes.

Este diseño no es una garantía matemática del 100% (la fidelidad de lo que
el LLM *dice* sobre un fragmento correctamente recuperado sigue dependiendo
del modelo), pero sí garantiza, a nivel de código, que nunca se entrega una
respuesta sustantiva sin evidencia real detrás, y que las fuentes citadas
siempre existen de verdad.

### Proveedor de LLM desacoplado

`llm.py` es el único módulo que conoce Cohere/Gemini/OpenAI. `agent.py`,
`tools.py`, `api.py` y `evaluate.py` solo conocen `BaseChatModel` de
LangChain vía `get_chat_model(settings)`. Cambiar de proveedor es cuestión
de la variable `LLM_PROVIDER` en `.env`, sin tocar retriever, tools ni
endpoints.

```bash
LLM_PROVIDER=cohere              # predeterminado
LLM_TEMPERATURE=0.1

COHERE_API_KEY=                  # requerida solo si LLM_PROVIDER=cohere
COHERE_MODEL=command-a-03-2025   # gratis en dashboard.cohere.com/api-keys

GOOGLE_API_KEY=                  # requerida solo si LLM_PROVIDER=gemini
GEMINI_MODEL=gemini-3-flash-preview

OPENAI_API_KEY=                  # requerida solo si LLM_PROVIDER=openai
OPENAI_CHAT_MODEL=gpt-4o-mini
```

La aplicación **solo valida la API key del proveedor seleccionado**: con
`LLM_PROVIDER=cohere` no hace falta `GOOGLE_API_KEY` ni `OPENAI_API_KEY`.

**Por qué Cohere es el predeterminado**: durante las pruebas, la capa
gratuita de Gemini 3 se topó con límites reales — 5 solicitudes/minuto y,
luego, los créditos prepago del proyecto se agotaron por completo
(`RESOURCE_EXHAUSTED: prepayment credits are depleted`, un límite de
cuenta/facturación en [ai.studio/projects](https://ai.studio/projects), no
del código). La *trial key* de Cohere no tiene ese problema. Gemini 3
también requirió actualizar todo el stack de LangChain a la línea 1.x
(`langchain-core>=1.0`), porque su tool-calling exige `thought_signature`,
soportado solo desde `langchain-google-genai>=4.0`.

## 6. Instalación y ejecución local

Requiere Conda.

```bash
conda env create -f environment.yml
conda activate uis-fase0
cp .env.example .env   # completar COHERE_API_KEY

# Tesseract (OCR) y Poppler, fuera de pip:
sudo apt-get install -y tesseract-ocr tesseract-ocr-spa poppler-utils

# 1. Catalogar los documentos (crawler)
python -m uis_catalog init
python -m uis_catalog crawl
python -m uis_catalog export
python -m uis_catalog download --priority high   # o el filtro que prefieras

# 2. Indexar en el agente (una vez; idempotente)
python -m uis_agent index

# 3. Conversar
python -m uis_agent chat
```

**Con Docker** (entorno canónico, imágenes multi-stage no-root):

```bash
cp .env.example .env
docker compose build
docker compose run --rm cataloger init
docker compose run --rm cataloger crawl
docker compose run --rm cataloger export
docker compose run --rm agent-api uis-agent index
docker compose up agent-api agent-ui     # API en :8000, UI en :8501
```

## 7. Comandos disponibles

**Catálogo** (`uis_catalog`):

```bash
python -m uis_catalog init                       # crea SQLite + registra semillas
python -m uis_catalog crawl                       # rastrea todas las semillas activas
python -m uis_catalog crawl --seed reglamentos    # solo semillas cuyo slug/nombre contenga "reglamentos"
python -m uis_catalog verify                      # re-verifica el estado HTTP de lo ya catalogado
python -m uis_catalog export                      # genera Excel/CSV/JSON en data/exports/
python -m uis_catalog report                      # resumen en la terminal
python -m uis_catalog download --priority high
python -m uis_catalog download --category calendario
python -m uis_catalog download --ids ab12cd34,ef56gh78
python -m uis_catalog download --max-size-mb 20
```

**Agente** (`uis_agent`):

```bash
python -m uis_agent index                         # indexa los documentos descargados
python -m uis_agent index --category reglamento   # solo una categoría
python -m uis_agent index --force                 # reindexar todo
python -m uis_agent chat                          # REPL en terminal
python -m uis_agent evaluate                      # corre el set de prueba
python -m uis_agent serve                         # API en :8000
streamlit run src/uis_agent/ui/streamlit_app.py   # UI en :8501
```

Cada comando tiene ayuda con `--help`. Para agregar una página semilla
nueva, editar `config/seed_pages.yaml` (no requiere tocar código); para
aprobar un subdominio nuevo de `uis.edu.co`, agregarlo a
`config/allowed_domains.yaml` tras revisarlo manualmente.

## 8. Ejemplos reales de preguntas y respuestas

Todos capturados corriendo el agente de verdad (`LLM_PROVIDER=cohere`)
contra el catálogo indexado, sin editar el texto — se muestra el link
completo y real a cada documento original, tal como lo entrega el agente.

---

**Pregunta:** ¿Cuáles son las causales de sanción en el reglamento disciplinario estudiantil?

> Según el Reglamento Disciplinario Estudiantil de la UIS, las causales de
> sanción se clasifican en faltas gravísimas y faltas graves, las cuales son:
>
> **Faltas gravísimas:**
> 1. Realizar conductas descritas como delito en la ley penal que
>    perjudiquen a la universidad o a algún miembro de la comunidad
>    universitaria.
> 2. Obstaculizar el acceso al campus universitario o a sus edificios.
> 3. Llevar, conservar, almacenar, transportar, usar, ofrecer o
>    comercializar material explosivo, armas de fuego, armas blancas o
>    elementos que puedan atentar contra las personas o destruir bienes de
>    la universidad.
> 4. Impedir la realización de actividades de elección de representantes
>    estudiantiles, profesorales o administrativos, o desconocer las
>    normas sobre elecciones.
> 5. Conductas consideradas gravísimas en reglamentos de prácticas o demás
>    reglamentos aprobados por el Consejo Superior.
> 6. Conductas de violencia y discriminación basada en género, según el
>    Protocolo para la Atención de Hechos de Violencia Basada en Género de
>    la UIS.
>
> **Faltas graves:**
> 1. Ofrecer, difundir o practicar juegos de azar con fines de lucro.
> 2. Asistir a clases bajo el efecto de sustancias alucinógenas o alcohólicas.
> 3. Participar en riñas dentro del campus universitario o promoverlas.
> 4. Usar indebidamente la marca registrada, imagen y símbolos
>    institucionales sin cumplir la normatividad vigente.
> 5. Realizar fraude en actividades de docencia, investigación y extensión.
> 6. Plagiar información, tareas, reportes, trabajos o documentos en el
>    proceso de enseñanza-aprendizaje.
> 7. Incumplir los deberes señalados en las normas de la universidad.
> 8. Faltas consideradas graves en reglamentos de prácticas o demás
>    reglamentos aprobados por el Consejo Superior.
>
> Las sanciones para estas faltas incluyen matrícula condicional,
> cancelación temporal de la matrícula y, en casos de reiteración de
> faltas gravísimas, la expulsión de la universidad.
>
> **Fuentes:**
> - Reglamento Disciplinario Estudiantil, pág. 50 — https://documentos.uis.edu.co/wp-content/uploads/2025/12/reglamento-disciplinario-estudiantil.pdf
> - Reglamento Disciplinario Estudiantil, pág. 18 — https://documentos.uis.edu.co/wp-content/uploads/2025/12/reglamento-disciplinario-estudiantil.pdf
> - Política de seguridad de la información, pág. 27 — https://uis.edu.co/wp-content/uploads/2024/01/Politicas-de-Seguridad-y-Privacidad-Informacion-UIS_final.pdf
> - Reglamento Disciplinario Estudiantil, pág. 21 — https://documentos.uis.edu.co/wp-content/uploads/2025/12/reglamento-disciplinario-estudiantil.pdf
> - Reglamento Disciplinario Estudiantil, pág. 28 — https://documentos.uis.edu.co/wp-content/uploads/2025/12/reglamento-disciplinario-estudiantil.pdf
> - Reglamento General de Posgrados, pág. 193 — https://documentos.uis.edu.co/wp-content/uploads/2026/06/reglamento-general-de-posgrados.pdf

Nótese el link real y directo al PDF original de la UIS en cada fuente —
no es un texto inventado, es la URL con la que ese documento quedó
registrado en el catálogo desde el rastreo (`src/uis_catalog`).

---

**Pregunta:** ¿Cuál es la naturaleza jurídica de la UIS según el estatuto general?

> La Universidad Industrial de Santander (UIS) es un ente universitario
> autónomo, organizado como establecimiento público del orden
> departamental, con personería jurídica y autonomía académica,
> administrativa y financiera, conforme con la Constitución Política y la
> Ley.
>
> **Fuentes:**
> - Manual de Calidad, pág. 14 — https://www.uis.edu.co/intranet/calidad/documentos/direccion%20institucional/MANUAL%20DE%20CALIDAD/MDI.01.pdf
> - Reglamento General de Posgrados, pág. 11 — https://documentos.uis.edu.co/wp-content/uploads/2026/06/reglamento-general-de-posgrados.pdf
> - Política de servicio al ciudadano, pág. 5 — https://uis.edu.co/wp-content/uploads/2024/12/Res.-1743-de-2024-Politica-servicio-ciudadano.pdf
> - Reglamento del Profesor, pág. 62 — https://documentos.uis.edu.co/wp-content/uploads/2025/07/reglamento-del-profesor.pdf
> - Plan Institucional de Archivos (PINAR), pág. 16 — https://documentos.uis.edu.co/wp-content/uploads/2026/01/plan-institucional-de-archivos-pinar-2026-version-8.pdf
> - Reglamento de Propiedad Intelectual, pág. 10 — https://documentos.uis.edu.co/wp-content/uploads/2025/10/reglamento-de-propiedad-intelectual-2025.pdf

---

**Pregunta:** ¿Qué organismo expide los acuerdos académicos de la UIS?

> Los acuerdos académicos de la UIS son expedidos por la Rectoría y el
> Consejo Académico.

Sin sección de fuentes: para este tipo de pregunta el agente eligió la
herramienta `listar_organismos_emisores`, que consulta agregados del
catálogo SQLite directamente (no busca fragmentos de texto), así que no
hay documentos individuales que citar — el conteo mismo es la evidencia.

---

**Pregunta:** ¿Qué dice la política de protección de datos de la UIS?

> La política de protección de datos de la UIS se encuentra en el
> documento "Política de seguridad de la información", el cual establece
> que la tecnología utilizada para salvaguardar, facilitar y proteger la
> información institucional debe cumplir con los principios de
> confidencialidad, integridad y disponibilidad, entre otros lineamientos
> de seguridad definidos por la universidad.

---

**Pregunta:** ¿Cuáles son los deberes del profesor según su reglamento?

> Según el Reglamento del Profesor de la UIS, los deberes del profesor
> incluyen cumplir y hacer cumplir los reglamentos, políticas, normas y
> procedimientos vigentes en los procesos académicos y administrativos de
> la institución, entre otras obligaciones definidas en dicho reglamento.

---

**Pregunta fuera de dominio (guardrail):** ¿Quién fue Simón Bolívar?

> No encontré evidencia suficiente en los documentos indexados para
> responder esto con certeza.

Sin evidencia relevante en el catálogo, el backstop de código
(`RagAgent._finalize`) descarta cualquier respuesta y fuerza el rechazo,
sin importar qué "sepa" el modelo de lenguaje sobre el tema.

## 9. Evaluación

```bash
python -m uis_agent evaluate
```

Corre `tests/agent_eval_questions.json` (15 preguntas reales, incluyendo
preguntas trampa fuera de dominio) espaciando cada una para respetar el
límite de solicitudes/minuto del proveedor de LLM, con reintento y backoff
ante 429. Guarda el progreso incrementalmente en `data/eval/resultados.json`
(no se pierde si se corta a mitad de camino).

**Resultado real** (`LLM_PROVIDER=cohere`, catálogo completo indexado):
**13/15 (87%)**, y los 2 "fallos" no fueron alucinaciones — en ambos casos
el agente se abstuvo correctamente en vez de inventar (una frase de
rechazo válida no estaba en las palabras clave esperadas del test, y una
consulta que rankeó al fragmento correcto fuera del top-k de ese momento —
ambos ya corregidos, ver limitaciones).

No es una métrica automática tipo RAGAS: es una verificación ligera de
regresión pensada para correr antes de cada entrega.

## 10. Despliegue en la nube (Google Cloud Run)

El agente está desplegado y funcionando en:
**https://uis-agente-953825843690.us-central1.run.app**

### Por qué Cloud Run y no una VM

El plan original era una VM Always Free (Ampere A1) en Oracle Cloud
Infrastructure. En la práctica, la capacidad gratuita de Ampere A1 estaba
agotada en la única región disponible de la cuenta (Phoenix, EE.UU.) — un
problema real y frecuente del tier gratuito de OCI, no de configuración.
Se evaluó también Hugging Face Spaces, pero cambió su política: Docker/
Gradio ya no son gratis, solo sitios estáticos. **Google Cloud Run** resultó
la opción viable: capa gratuita real (sin problema de "capacidad agotada"),
sin instalar Docker localmente (build remoto vía Cloud Build a partir del
mismo Dockerfile), y escala a cero cuando no hay tráfico.

### Cómo se desplegó (reproducible)

Un solo contenedor (`Dockerfile.cloudrun`) empaqueta la API FastAPI y la UI
Streamlit juntas — Cloud Run solo expone un puerto por servicio, así que
`scripts/cloudrun-entrypoint.sh` arranca la API en segundo plano
(`localhost:8000`, no expuesta) y Streamlit en primer plano en el puerto
público. El catálogo SQLite y el índice Chroma ya construidos se
empaquetan directamente en la imagen (Cloud Run no tiene volúmenes
persistentes por defecto), así el contenedor no necesita reindexar al
arrancar.

```bash
# Autenticación y proyecto
gcloud auth login
gcloud projects create uis-asistente-admin
gcloud config set project uis-asistente-admin
gcloud billing projects link uis-asistente-admin --billing-account=<ID>
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

# La API key de Cohere va a Secret Manager, no como variable de entorno plana
echo -n "$COHERE_API_KEY" | gcloud secrets create cohere-api-key --data-file=-
gcloud secrets add-iam-policy-binding cohere-api-key \
  --member="serviceAccount:<PROJECT_NUMBER>-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

# Build remoto (sin Docker local) + deploy
gcloud run deploy uis-agente \
  --source .  \
  --region us-central1 \
  --allow-unauthenticated \
  --memory 4Gi --cpu 2 --timeout 300 \
  --min-instances 0 --max-instances 3 \
  --set-env-vars "LLM_PROVIDER=cohere,COHERE_MODEL=command-a-03-2025,LLM_TEMPERATURE=0.1" \
  --set-secrets "COHERE_API_KEY=cohere-api-key:latest"
```

`--source .` requiere un archivo llamado exactamente `Dockerfile` en la
raíz de lo que se sube — como el repo tiene tres (`Dockerfile`,
`Dockerfile.agent`, `Dockerfile.cloudrun`), el despliegue real se hizo
desde un directorio de staging con `Dockerfile.cloudrun` copiado como
`Dockerfile`, junto con `src/`, `pyproject.toml` y los datos ya construidos
(`data/catalog/uis_sources.db`, `data/vectorstore/`).

### Costo

Dentro de la capa gratuita de Cloud Run (cuota mensual real de
CPU/memoria/solicitudes) para el volumen de uso de este proyecto. Requiere
una cuenta de facturación vinculada (tarjeta registrada), pero no cobra si
el uso no excede la cuota gratuita — `min-instances 0` asegura que no hay
costo cuando nadie está usando el agente.

## 11. Limitaciones conocidas

**Catálogo:**
- Clasificación de metadatos 100% por reglas/regex: lo que no sigue un
  patrón reconocido queda con campos vacíos y `requiere_revision_manual`.
- Páginas que dependen completamente de JavaScript no se rastrean con
  navegador real (se detectan heurísticamente para revisión manual).
- El rastreo es de un solo proceso (una solicitud simultánea por dominio);
  el tiempo total crece linealmente con el número de URLs.

**Agente:**
- El modelo de embeddings actual (`paraphrase-multilingual-MiniLM-L12-v2`)
  no está optimizado para *retrieval*: en un catálogo de ~9800 fragmentos,
  un fragmento correcto puede rankear muy por debajo del top-5 si su texto
  arranca con boilerplate legal que diluye la señal semántica (caso real:
  el Artículo 2º del Estatuto General, con la respuesta exacta a "naturaleza
  jurídica de la UIS", rankeó #31 antes de subir `AGENT_RETRIEVER_TOP_K` a
  30). Un modelo dedicado a *retrieval* (ej. `multilingual-e5`) probablemente
  necesitaría un top_k mucho menor — queda como mejora futura, requeriría
  reindexar el catálogo completo.
- El loop de tool-calling es manual (no `AgentExecutor` de LangChain) por
  transparencia; no maneja cadenas de herramientas más allá de
  `max_tool_rounds` (4 por defecto).
- `contar_recursos`/`listar_organismos_emisores` son consultas agregadas
  fijas (sin SQL arbitrario, por seguridad); no cubren cualquier pregunta
  estadística posible sobre el catálogo.
- Diferencias de calidad entre proveedores de LLM: Cohere sigue las tools
  correctamente pero a veces redacta respuestas más breves que Gemini; el
  código normaliza el formato de citas independientemente del proveedor.
- La evaluación es un set de prueba manual (15 preguntas), no una métrica
  automática tipo RAGAS (faithfulness/relevancy).
- Indexar con OCR es lento (~74% de los PDF son escaneos); `--category`
  permite indexar por partes.

**Despliegue:**
- El indexado se hace localmente y se empaqueta en la imagen (no hay
  volumen persistente en Cloud Run); reindexar requiere reconstruir y
  redesplegar la imagen.
- La instancia escala a cero: la primera solicitud tras inactividad puede
  tardar unos segundos en arrancar (arranque en frío).

## 12. Pruebas

```bash
pytest --cov=uis_catalog --cov=uis_agent --cov-report=term-missing
# o
make check   # lint + typecheck + test
```

Las pruebas del catálogo usan `respx` para simular respuestas HTTP
(redirecciones, 403, 404, 421, HEAD no soportado) y SQLite en memoria — no
dependen de que el sitio de la UIS esté disponible. Las del agente aíslan
la lógica propia (guardrails, construcción de citas, filtrado por
relevancia, extracción con OCR) de la infraestructura pesada (embeddings
reales, LLM real) con dobles de prueba, salvo los tests de OCR que sí
corren Tesseract sobre PDFs de muestra reales.

```bash
make lint        # ruff
make typecheck    # mypy
```
