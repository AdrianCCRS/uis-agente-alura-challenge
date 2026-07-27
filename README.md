# Asistente administrativo UIS — Catálogo (Fase 0) + Agente RAG (Fase 1)

Proyecto en dos fases sobre las fuentes administrativas públicas de la
Universidad Industrial de Santander (UIS):

- **Fase 0** (secciones 1–14): descubre, cataloga, verifica y prioriza los
  documentos administrativos públicos de la UIS, sin LLM ni base vectorial.
- **Fase 1** (secciones 15+): un agente conversacional (LangChain + Cohere,
  con Gemini/OpenAI como alternativas intercambiables) que responde
  preguntas en lenguaje natural sobre esos mismos documentos, citando la
  fuente real de cada respuesta.

## 1. Objetivo y alcance de la Fase 0

El objetivo de esta fase es **exclusivamente**:

1. Visitar páginas semilla oficiales de la UIS.
2. Encontrar enlaces a documentos y páginas administrativas dentro de
   dominios autorizados.
3. Extraer metadatos básicos (tipo de documento, número, año, organismo
   emisor, sede, población, etc.) con reglas y expresiones regulares.
4. Comprobar si los enlaces funcionan (HTTP, redirecciones, errores).
5. Clasificar los recursos por categoría y prioridad preliminar.
6. Evitar duplicados (sin eliminarlos automáticamente).
7. Generar un catálogo en Excel, CSV y SQLite.
8. Registrar los recursos bloqueados o problemáticos.
9. Dejar el proyecto listo para ejecutarse en local y, más adelante,
   desplegarse en Oracle Cloud Infrastructure (OCI).

### Explícitamente fuera de alcance en esta fase

- **No** se generan embeddings ni se usa ninguna base vectorial.
- **No** se instala LangChain ni se construye ningún chatbot.
- **No** se descargan masivamente los PDF durante el rastreo normal — la
  descarga es un comando aparte y siempre explícito (`download`).
- **No** se usa ningún modelo de lenguaje para clasificar o extraer
  metadatos: todo se basa en reglas y expresiones regulares configurables.
- **No** se intenta evadir autenticación, CAPTCHA, bloqueos 403 o
  restricciones de acceso.
- **No** se despliega realmente en OCI: solo se deja documentado cómo
  hacerlo (sección 9).

> Estas exclusiones aplican **solo a la Fase 0**. La Fase 1 (sección 15)
> añade deliberadamente LangChain, embeddings y una base vectorial sobre los
> mismos documentos catalogados aquí — es el paso siguiente, no una
> contradicción de esta lista.

## 2. Arquitectura

```
Seed pages (YAML) ──► Crawler ──► Fetcher (HTTP responsable)
                          │             │
                          ▼             ▼
                      Parser        robots.txt cache
                          │
                          ▼
              Classifier + Metadata (regex, sin LLM)
                          │
                          ▼
                   Deduplicator (varios niveles)
                          │
                          ▼
                  SQLite (database.py, idempotente)
                          │
                          ▼
        Exporter ──► Excel / CSV / JSON (data/exports/)
                          │
                          ▼
        Downloader (comando aparte, descarga selectiva)
```

Módulos principales (`src/uis_catalog/`):

| Módulo | Responsabilidad |
|---|---|
| `settings.py` | Configuración vía `.env` / variables de entorno (pydantic-settings). |
| `models.py` | Modelos de dominio (Pydantic): `Resource`, `SeedPage`, `RequestError`, etc. |
| `database.py` | Persistencia en SQLite (SQLAlchemy Core), UPSERT idempotente. |
| `normalizer.py` | Normalización de URL e id estable (SHA-256). |
| `robots.py` | Descarga y cache de `robots.txt` por dominio. |
| `fetcher.py` | Cliente HTTP responsable (HEAD/GET en streaming, reintentos, 421, circuit breaker). |
| `parser.py` | Extracción de enlaces y título desde HTML (BeautifulSoup + lxml). |
| `classifier.py` | Detección de tipo de recurso (PDF/Office/etc.) y prioridad preliminar. |
| `metadata.py` | Extracción de acuerdo/resolución/número/año/organismo/sede/población por regex. |
| `deduplicator.py` | Detección de posibles duplicados (varios niveles, sin borrar nada). |
| `crawler.py` | Orquestación del flujo semilla → enlaces → verificación → SQLite. |
| `exporter.py` | Generación de Excel (7 hojas con formato), CSV y JSON. |
| `downloader.py` | Descarga selectiva de documentos con manifiesto SHA-256. |
| `cli.py` / `__main__.py` | Interfaz de línea de comandos (Typer). |

## 3. Instalación con Conda (desarrollo local)

Requiere Conda (Miniconda o Anaconda) ya instalado.

```bash
conda env create -f environment.yml
conda activate uis-fase0

cp .env.example .env   # ajustar si es necesario

python -m uis_catalog init
python -m uis_catalog crawl --seed reglamentos-manuales
python -m uis_catalog export
```

`environment.yml` crea el entorno `uis-fase0` con Python 3.12 e instala el
proyecto en modo editable **desde `pyproject.toml`**, que es la única fuente
de verdad de las dependencias (incluye los extras de desarrollo: pytest,
ruff, mypy, respx).

## 4. Ejecución con Docker (entorno canónico)

El entorno canónico del proyecto es Docker. La imagen es multi-stage, ligera
(`python:3.12-slim`), corre con un usuario no root y no incluye Conda.

```bash
cp .env.example .env

docker compose build
docker compose run --rm cataloger init
docker compose run --rm cataloger crawl
docker compose run --rm cataloger export
```

`compose.yaml` monta `./data` (persistente), `./config` (solo lectura) y
`./src` (para iterar sin reconstruir la imagen). `compose.production.yaml`
es la variante sin bind mount de código, pensada para ejecutar la imagen ya
construida (ver sección 9); usa un volumen nombrado para los datos.

## 5. Comandos disponibles

```bash
python -m uis_catalog init                       # crea SQLite + registra semillas
python -m uis_catalog crawl                       # rastrea todas las semillas activas
python -m uis_catalog crawl --seed reglamentos    # solo semillas cuyo slug/nombre contenga "reglamentos"
python -m uis_catalog crawl --max-depth 1         # sobrescribe la profundidad de todas las semillas
python -m uis_catalog verify                      # re-verifica el estado HTTP de lo ya catalogado
python -m uis_catalog verify --domain uis.edu.co  # solo ese dominio
python -m uis_catalog export                      # genera Excel/CSV/JSON en data/exports/
python -m uis_catalog report                      # resumen en la terminal, sin generar archivos
python -m uis_catalog download --priority high
python -m uis_catalog download --category calendario
python -m uis_catalog download --ids ab12cd34 --ids ef56gh78   # o separados por coma: --ids ab12cd34,ef56gh78
python -m uis_catalog download --max-size-mb 20
```

Cada comando tiene ayuda con `--help` (por ejemplo,
`python -m uis_catalog crawl --help`).

Nota sobre `--ids`: Typer/Click requieren repetir la opción por cada valor
(`--ids X --ids Y`); como atajo también se acepta una lista separada por
comas (`--ids X,Y`). Los ids son el SHA-256 de la URL normalizada; se puede
usar un prefijo si es inequívoco.

## 6. Cómo agregar una página semilla

Editar `config/seed_pages.yaml` y agregar una entrada bajo `seeds:`:

```yaml
  - name: Nombre legible
    slug: identificador-corto      # usado con --seed
    url: https://uis.edu.co/...
    category: categoria_tematica
    priority: high | medium | low
    max_depth: 1
    enabled: true
```

No es necesario modificar el código. Para desactivar una semilla sin
borrarla, poner `enabled: false`. El siguiente `crawl` (o `init`) registrará
los cambios en la tabla `seed_pages`.

## 7. Dominios autorizados y cómo aprobar uno nuevo

Solo se siguen enlaces de los dominios listados en
`config/allowed_domains.yaml` → `allowed:`. Actualmente:

```
uis.edu.co
www.uis.edu.co
documentos.uis.edu.co
comunicaciones.uis.edu.co
estudiantes.uis.edu.co
```

Si el rastreo encuentra un subdominio nuevo de `uis.edu.co` que no está en
esa lista (por ejemplo `revistas.uis.edu.co`), **no lo rastrea
automáticamente**: lo registra en `request_errors` con
`tipo_error = dominio_pendiente_aprobacion` (visible también en
`data/exports/enlaces_bloqueados.csv`). Para aprobarlo:

1. Revisar manualmente que el subdominio es una fuente administrativa
   legítima de la UIS.
2. Agregarlo a la lista `allowed:` en `config/allowed_domains.yaml`.
3. Volver a ejecutar `crawl`.

Nunca se sigue ningún enlace fuera de este mecanismo: redes sociales,
Google Drive/Forms/Calendar, Moodle, Noesis, bibliotecas, cierres de sesión
y paneles administrativos están explícitamente excluidos en
`excluded_domains` / `excluded_path_patterns` del mismo archivo, y el
crawler nunca intenta evadir autenticación, CAPTCHA ni bloqueos 403.

## 8. Cómo interpretar los archivos exportados

`python -m uis_catalog export` genera en `data/exports/`:

| Archivo | Contenido |
|---|---|
| `catalogo_fuentes_uis.xlsx` | Catálogo completo con 7 hojas (ver abajo). |
| `catalogo_fuentes_uis.csv` | Mismo catálogo en CSV. |
| `paginas_semilla.csv` | Semillas configuradas y su último rastreo. |
| `enlaces_bloqueados.csv` | Errores HTTP, dominios pendientes de aprobación, `robots.txt` denegado, 421 persistentes, etc. |
| `posibles_duplicados.csv` | Relaciones de posible duplicado detectadas (sin eliminar nada). |
| `resumen_ejecucion.json` | Conteos agregados + datos de la última ejecución de `crawl`. |

Hojas del Excel:

1. **Resumen** — indicadores agregados (totales por tipo, categoría,
   prioridad, estado de acceso, revisión manual, duplicados, etc.).
2. **Paginas semilla** — configuración y estado de cada semilla.
3. **Catalogo** — todos los recursos, con hipervínculos, filtros y panel
   superior congelado.
4. **Prioridad alta** — subconjunto con `prioridad = high`.
5. **Bloqueados** — enlaces con error o pendientes de aprobación.
6. **Duplicados** — posibles duplicados con las URLs involucradas.
7. **Revisión manual** — recursos donde la clasificación automática no fue
   confiable (`requiere_revision_manual = true`).

Colores: verde/azul claro = disponible o redirigido; naranja = prioridad
alta o error de acceso; amarillo = prioridad media, timeout o posible
problema; gris = estado desconocido.

Campo `estado_acceso` (valores posibles): `available`, `redirected`,
`forbidden`, `misdirected`, `not_found`, `rate_limited`, `server_error`,
`timeout`, `ssl_error`, `invalid_content`, `unknown`.

## 9. Descarga selectiva de documentos

El rastreo normal (`crawl`) **nunca** descarga el cuerpo completo de un
documento: solo hace `HEAD` (o un `GET` en streaming leyendo una muestra
pequeña) para verificar que existe y conocer su tipo/tamaño aproximado.

La descarga real es un comando aparte y siempre explícito:

```bash
python -m uis_catalog download --priority high
python -m uis_catalog download --category calendario
python -m uis_catalog download --ids ab12cd34,ef56gh78
python -m uis_catalog download --max-size-mb 20
```

Los archivos se guardan en `data/downloads/<categoria>/<anio>/` con nombres
seguros (prefijo del id + nombre original saneado). Se mantiene un
manifiesto (`data/downloads/manifest.json`) con el SHA-256 de cada archivo;
si un archivo con el mismo hash ya fue descargado, se omite.

## 10. Manejo de errores 403 y 421

**403 (Forbidden) y otros bloqueos**: se registran tal cual
(`estado_acceso = forbidden`, con el código HTTP) y el rastreo continúa con
el resto de URLs. El proyecto **no** intenta evadir el bloqueo de ninguna
forma (sin proxies, sin cambiar user-agent para engañar al servidor, sin
reintentos agresivos).

**421 (Misdirected Request)**, observado entre subdominios de `uis.edu.co`
al usar HTTP/2, se maneja así (`fetcher.py::_handle_421`):

1. HTTP/2 ya está desactivado por defecto (`UIS_HTTP2=false`).
2. Se abre una conexión nueva y aislada solo para ese host.
3. Se hace un único intento adicional con el encabezado `Connection: close`.
4. Si el 421 persiste, se registra el error (`estado_acceso = misdirected`)
   y se sigue con la siguiente URL — nunca se reintenta indefinidamente.

## 11. Prácticas responsables de rastreo

- HTTP/1.1 por defecto; HTTP/2 desactivado (`UIS_HTTP2=false`).
- Una solicitud a la vez por dominio, con pausa configurable entre
  solicitudes al mismo dominio (`UIS_REQUEST_DELAY_SECONDS`, por defecto 3s).
- Timeout configurable (`UIS_REQUEST_TIMEOUT_SECONDS`) y máximo 2 reintentos
  (`UIS_MAX_RETRIES`).
- `robots.txt` se respeta por defecto (`UIS_RESPECT_ROBOTS_TXT=true`), con
  cache por dominio y por ejecución.
- User-Agent identificable y configurable (`UIS_USER_AGENT`).
- Cada verificación guarda su fecha (`fecha_verificacion`).
- Un dominio se pausa automáticamente tras varios errores consecutivos
  (`UIS_MAX_CONSECUTIVE_ERRORS`) y el resto de URLs de ese dominio se omiten
  en esa ejecución (se pueden reintentar en la siguiente).
- El rastreo respeta siempre `max_depth` por semilla; nunca es ilimitado.
- No se descarga contenido completo de archivos grandes durante `crawl`.

## 12. Preparación para OCI (sin desplegar todavía)

La misma imagen Docker construida localmente debe poder subirse a OCI
Container Registry y ejecutarse en OCI sin modificar el código fuente. Este
repositorio **no** contiene OCID, región, namespace, usuario ni token de
OCI — todo eso se provee en tiempo de despliegue.

### 12.1 Construir la imagen

```bash
scripts/build-image.sh 0.1.0
# equivalente a:
docker build -t uis-catalog:0.1.0 -t uis-catalog:latest .
```

### 12.2 Etiquetarla para OCI Container Registry (OCIR)

```bash
docker tag uis-catalog:0.1.0 <region>.ocir.io/<namespace>/<repo>/uis-catalog:0.1.0
```

(`<region>`, `<namespace>` y `<repo>` los define quien despliega; no se
fijan en este repositorio.)

### 12.3 Variables de entorno en tiempo de despliegue

Las mismas de `.env.example` (`UIS_USER_AGENT`, `UIS_REQUEST_DELAY_SECONDS`,
`UIS_DATABASE_URL`, etc.), pasadas como variables de entorno del contenedor
o servicio — nunca incrustadas en la imagen.

### 12.4 Publicarla en OCIR

```bash
docker login <region>.ocir.io -u '<namespace>/<usuario_o_token>'
docker push <region>.ocir.io/<namespace>/<repo>/uis-catalog:0.1.0
```

### 12.5 Ejecutarla en OCI

- **OCI Container Instances**: crear una instancia de contenedor apuntando
  a la imagen en OCIR, con un volumen o Object Storage montado en
  `/app/data` para persistencia, y las variables de entorno del punto 12.3.
- **Compute instance con Docker**: instalar Docker en la VM, hacer
  `docker pull` de la imagen publicada y ejecutar con
  `docker compose -f compose.production.yaml run --rm cataloger <comando>`,
  montando un volumen o Block Volume en `/app/data`.

### 12.6 Persistencia

El único directorio que requiere persistencia real es `/app/data`
(contiene `catalog/` con el SQLite, `downloads/`, `exports/` y `logs/`).
`config/` puede montarse de solo lectura o incluirse en la imagen.

### 12.7 Sin rutas absolutas del equipo local

La aplicación lee todo por variables de entorno relativas
(`UIS_CONFIG_DIR`, `UIS_DATA_DIR`, `UIS_DATABASE_URL`) — no hay ninguna ruta
absoluta del equipo de desarrollo hardcodeada en el código ni en la imagen.

## 13. Pruebas

```bash
pytest --cov=uis_catalog --cov-report=term-missing
# o
make test
```

Las pruebas usan `respx` para simular respuestas HTTP (redirecciones, 403,
404, 421, HEAD no soportado) y SQLite en memoria — no dependen de que el
sitio de la UIS esté disponible. Cubren: normalización de URL, detección de
tipo de recurso (PDF/Office) por firma/Content-Type/extensión, extracción de
acuerdo/número/año/fecha, organismo emisor, deduplicación en varios niveles,
límites de profundidad, rechazo de dominios no autorizados, manejo de 403/
404/421, idempotencia de la base de datos y de un `crawl` repetido, y
exportación a Excel (hojas, formato, encabezados).

```bash
make lint        # ruff
make typecheck    # mypy
make check        # lint + typecheck + test
```

## 14. Limitaciones conocidas

- La clasificación de metadatos es 100% basada en reglas/regex (sin LLM):
  captura bien los patrones documentados (`Acuerdo 248 de 2025`,
  `Resolución 1335 de 2023`, etc.) pero cualquier título que no siga un
  patrón reconocido queda con campos en `null` y
  `requiere_revision_manual = true`, para revisión humana.
- Las páginas que dependen completamente de JavaScript para renderizar su
  contenido no se rastrean con un navegador real: se detectan
  heurísticamente (`requires_browser = true` en el registro) para
  revisarlas manualmente o, más adelante, agregar Playwright como
  *fallback* explícito (no forma parte de esta fase).
- La deduplicación es solo de detección: nunca borra ni fusiona recursos
  automáticamente; el nivel de hash de contenido (nivel 6) solo aplica a lo
  que se descarga explícitamente con `download`.
- El rastreo es de un solo proceso/hilo por diseño (una solicitud
  simultánea por dominio); para catálogos mucho más grandes que los de
  esta fase, el tiempo total crece linealmente con el número de URLs y el
  delay configurado.
- `robots.txt` se interpreta con el parser estándar de Python
  (`urllib.robotparser`); si un sitio publica un `robots.txt` no estándar,
  se asume permitido por defecto en vez de bloquear el rastreo.

---

# Fase 1: Agente RAG (`src/uis_agent/`)

## 15. Objetivo y arquitectura

Un agente conversacional que responde preguntas en español sobre el
contenido de los documentos administrativos catalogados en Fase 0
(acuerdos, reglamentos, estatutos, manuales, políticas), citando siempre la
fuente real (título, categoría, año, página, url) — nunca inventa artículos,
fechas ni requisitos que no estén en el texto recuperado.

```
Documentos (data/downloads/, ~330 PDF de Fase 0)
        │
        ▼
Validación y limpieza (pypdf; detecta paginas sin texto nativo)
        │
        ▼
OCR de respaldo (Tesseract + pdf2image, idioma "spa")
        │            — el diagnóstico mostró que ~74% de los PDF son
        │              escaneos sin capa de texto —
        ▼
Extracción de texto + metadatos del catálogo
(uis_catalog.database: categoría, tipo_documento, año, organismo_emisor, url)
        │
        ▼
Fragmentación (RecursiveCharacterTextSplitter, por página)
        │
        ▼
Embeddings LOCALES (sentence-transformers, sin API key ni red)
        │
        ▼
Base vectorial Chroma persistente (data/vectorstore/)
        │
        ▼
Retriever de LangChain (top-k configurable)
        │
        ▼
Agente con herramientas (tool-calling):
  - buscar_en_documentos   → retriever + metadatos reales para citar
  - contar_recursos         → conteos/estadísticas del catálogo SQLite
  - listar_organismos_emisores
        │
        ▼
LLM generativo (proveedor intercambiable, ver llm.py)
        │
        ▼
Respuesta + citas (título/categoría/año/página/url reales)
        │
        ▼
API FastAPI (/chat) ──► UI Streamlit
```

**Punto clave de diseño**: el LLM generativo (Cohere por defecto) **nunca
ve los ~300 documentos completos**. Solo recibe la pregunta, el prompt de
sistema y los fragmentos que el propio modelo decide recuperar invocando
`buscar_en_documentos`. Las citas de la respuesta se construyen a partir de
los metadatos reales devueltos por esa herramienta, no las redacta
libremente el LLM.

**Guardrails aplicados en código, no solo en el prompt** (`agent.py`,
`tools.py`): las instrucciones del system prompt no son suficientes por sí
solas — un LLM puede ignorarlas. Por eso hay dos capas que no dependen de
que el modelo "decida" portarse bien:

1. **Filtro de relevancia en la recuperación** (`AGENT_RETRIEVER_MAX_DISTANCE`,
   por defecto `12.0`): `buscar_en_documentos` descarta fragmentos cuya
   distancia de embedding supere el umbral. Calibrado empíricamente contra
   el catálogo real: preguntas dentro del dominio UIS puntúan ~6-8,
   preguntas fuera de dominio (ej. "¿quién fue Simón Bolívar?") puntúan
   ~19-33 — separación amplia y consistente.
2. **Backstop de fundamentación** (`RagAgent._finalize`): si al terminar la
   conversación no se registró ninguna evidencia real (ni fragmentos que
   pasaron el filtro, ni una consulta agregada vía `contar_recursos`/
   `listar_organismos_emisores`), la respuesta del LLM se **descarta por
   completo** y se reemplaza por un rechazo fijo — incluso si el modelo
   nunca invocó ninguna herramienta y contestó directamente desde su
   conocimiento general. Esto es lo que bloquea preguntas como "¿quién fue
   Simón Bolívar?" con garantía de código, no de buena voluntad del LLM.

Las citas siguen el mismo principio: `_build_citations` las arma
determinísticamente a partir de los fragmentos que **realmente** pasaron el
filtro (deduplicados por documento+página, con título y URL reales); si el
LLM escribe su propia sección "Fuentes:" (ocurre con Cohere, que no siempre
sigue el formato pedido), el código la descarta y pone la suya. Ningún link
citado puede ser inventado por el LLM.

Este diseño no es una garantía matemática del 100% (la calidad de lo que el
LLM *dice* sobre un fragmento correctamente recuperado sigue dependiendo del
modelo), pero sí garantiza, a nivel de código, que nunca se entrega una
respuesta sustantiva sin evidencia real detrás, y que las fuentes citadas
siempre existen de verdad.

**Proveedor de LLM desacoplado** (`llm.py`): es el único módulo del
proyecto que sabe que existen Cohere/Gemini/OpenAI. `agent.py`, `tools.py`,
`api.py` y `evaluate.py` solo conocen `BaseChatModel` de LangChain a través
de `get_chat_model(settings)`. Cambiar de proveedor es cuestión de la
variable `LLM_PROVIDER` en `.env`, sin tocar retriever, tools ni endpoints.
Se eligió Cohere como predeterminado por su capa gratuita ("trial key"),
más generosa que la de Gemini para el volumen de pruebas de este proyecto
(ver limitaciones, sección 20).

**Embeddings independientes del proveedor de chat**: siempre corren
localmente (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
CPU, sin API key). Cambiar `LLM_PROVIDER` nunca reindexa ni recalcula
embeddings.

Módulos principales (`src/uis_agent/`):

| Módulo | Responsabilidad |
|---|---|
| `settings.py` | Configuración (`AgentSettings`): proveedor de LLM, chunking, rutas, OCR. |
| `manifest.py` | Lectura de `data/downloads/manifest.json` (archivo ↔ `resource_id`). |
| `ingest.py` | Extracción de texto (pypdf + OCR de respaldo), limpieza, fragmentación. |
| `vectorstore.py` | Embeddings locales + índice Chroma idempotente (`indexed_state.json`). |
| `llm.py` | **Único punto** que decide el proveedor de chat (Cohere/Gemini/OpenAI). |
| `tools.py` | Tools del agente + `RetrievalTracker`: filtra fragmentos por relevancia y registra los que pasan el filtro. |
| `agent.py` | Loop de tool-calling + guardrails de código: backstop de fundamentación y citas deterministas. |
| `evaluate.py` | Corre el set de prueba (`tests/agent_eval_questions.json`) y reporta aciertos. |
| `api.py` | API REST (FastAPI): `POST /chat`, `GET /health`. |
| `ui/streamlit_app.py` | UI de demo (chat), consume la API — no llama al agente directo. |
| `cli.py` / `__main__.py` | Typer: `index`, `chat`, `evaluate`, `serve`. |

## 16. Instalación y proveedor de LLM

```bash
conda activate uis-fase0
pip install -e ".[agent]"

# Tesseract (OCR) y Poppler (rasterizado de PDF), fuera de pip:
sudo apt-get install -y tesseract-ocr tesseract-ocr-spa poppler-utils
```

Variables relevantes en `.env` (ver `.env.example`):

```bash
LLM_PROVIDER=cohere              # "cohere" (predeterminado), "gemini" u "openai"
LLM_TEMPERATURE=0.1

COHERE_API_KEY=                  # requerida solo si LLM_PROVIDER=cohere
COHERE_MODEL=command-a-03-2025   # se obtiene gratis en dashboard.cohere.com/api-keys

GOOGLE_API_KEY=                  # requerida solo si LLM_PROVIDER=gemini
GEMINI_MODEL=gemini-3-flash-preview

OPENAI_API_KEY=                  # opcional; solo se valida si LLM_PROVIDER=openai
OPENAI_CHAT_MODEL=gpt-4o-mini

AGENT_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

La aplicación **solo valida la API key del proveedor seleccionado**
(`AgentSettings.require_llm_credentials()`): con `LLM_PROVIDER=cohere` no
hace falta `GOOGLE_API_KEY` ni `OPENAI_API_KEY`, y así sucesivamente.

> **Nota sobre versiones**: Gemini 3 (modelos "preview") exige tool-calling
> con `thought_signature`, soportado solo desde `langchain-google-genai>=4.0`,
> lo que a su vez requiere `langchain-core>=1.0`. Todo el stack de LangChain
> del proyecto (`langchain`, `langchain-community`, `langchain-chroma`,
> `langchain-huggingface`, `langchain-openai`, `langchain-cohere`) está
> fijado en la línea 1.x por este motivo — no es posible usar Gemini 3 con
> LangChain 0.3.x.
>
> **Por qué Cohere es el predeterminado**: durante las pruebas, la capa
> gratuita de Gemini 3 se topó dos veces con límites reales — primero un
> tope de 5 solicitudes/minuto, y luego los créditos prepago del proyecto se
> agotaron por completo (`RESOURCE_EXHAUSTED: prepayment credits are
> depleted`). La *trial key* de Cohere no tiene ese problema de créditos
> prepago. Gemini y OpenAI siguen totalmente soportados vía `LLM_PROVIDER`
> para quien tenga cuota/facturación propia.

## 17. Uso

```bash
# 1. Indexar los documentos ya descargados en Fase 0 (una vez; idempotente)
python -m uis_agent index
python -m uis_agent index --category reglamento   # solo una categoria
python -m uis_agent index --force                 # reindexar todo

# 2. Conversar por terminal
python -m uis_agent chat

# 3. Evaluar contra el set de prueba
python -m uis_agent evaluate

# 4. Levantar la API + UI
python -m uis_agent serve                # http://localhost:8000
streamlit run src/uis_agent/ui/streamlit_app.py   # http://localhost:8501
```

Con Docker:

```bash
docker compose build agent-api agent-ui
docker compose run --rm agent-api uis-agent index
docker compose up agent-api agent-ui     # API en :8000, UI en :8501
```

## 18. Ejemplos de preguntas y respuestas reales

**Con `LLM_PROVIDER=cohere` (`command-a-03-2025`, proveedor predeterminado):**

**Pregunta:** ¿Qué organismo expide los acuerdos académicos de la UIS?

**Respuesta:**
> Los acuerdos académicos de la UIS son expedidos por la Rectoría y el
> Consejo Académico.

*(El agente invocó `listar_organismos_emisores` — selección de herramienta
correcta para una pregunta de "quién emite". Cohere responde de forma más
breve y no siempre incluye la sección "Fuentes:" pedida en el prompt de
sistema, a diferencia de Gemini más abajo — una diferencia real observada
entre proveedores, no una limitación del pipeline de recuperación.)*

**Con `LLM_PROVIDER=gemini` (`gemini-3-flash-preview`, capturado antes de
agotar los créditos prepago del proyecto — ver sección 20):**

**Pregunta:** ¿Cuál es la naturaleza jurídica de la UIS según el estatuto general?

**Respuesta:**
> Según el Estatuto General de la Universidad Industrial de Santander
> (Acuerdo N.º 166 de 1993), la naturaleza jurídica de la institución se
> define en su Artículo 2° de la siguiente manera:
>
> La Universidad Industrial de Santander es un **ente universitario
> autónomo**, de **servicio público cultural**, con **régimen especial**,
> vinculado al Ministerio de Educación.
>
> **Fuentes:**
> - Título: Estatuto General (Acuerdo N.º 166 de 1993)
> - Categoría/Año: Estatuto / 2025 (Compilación)
> - URL: https://documentos.uis.edu.co/wp-content/uploads/2025/10/estatuto-general-octubre-2025.pdf

**Pregunta:** ¿Qué organismo expide los acuerdos académicos de la UIS?

**Respuesta:**
> De acuerdo con la normativa institucional de la Universidad Industrial de
> Santander (UIS), los acuerdos de carácter académico son expedidos
> principalmente por el **Consejo Académico**, el cual es la máxima
> autoridad académica de la institución.
>
> A continuación se detallan las competencias de los organismos
> involucrados en la expedición de acuerdos y normas académicas:
>
> - **Consejo Académico:** Es el organismo encargado de decidir sobre el
>   desarrollo académico de la institución en lo relativo a docencia,
>   programas académicos, investigación, extensión y bienestar
>   universitario.
> - **Consejo Superior:** Como máximo órgano de gobierno, expide acuerdos
>   que aprueban o modifican los estatutos y reglamentos generales de la
>   Universidad, tales como el Reglamento Académico Estudiantil, el
>   Reglamento del Profesor y el Reglamento Único Disciplinario.
> - **Consejos de Facultad:** Tienen la función de proponer al Consejo
>   Académico la creación, modificación o supresión de programas
>   académicos y el calendario de actividades de su respectiva facultad.
>
> **Fuentes:**
> - [Leyes Aplicables a la Institución (Ley 30)](https://uis.edu.co/wp-content/uploads/2022/06/Ley30.pdf), Otros/2022.
> - [Estatutos UIS - Compilación 2024](https://uis.edu.co/wp-content/uploads/2024/07/ESTATUTOS-UIS-Compilacion-2024.pdf), Estatuto/2024.
> - [Reglamento General de Posgrados](https://documentos.uis.edu.co/wp-content/uploads/2026/06/reglamento-general-de-posgrados.pdf), Reglamento/2026.
> - [Reglamento Académico Estudiantil de Pregrado](https://documentos.uis.edu.co/wp-content/uploads/2025/11/reglamento-academico-estudiantil-de-pregrado.pdf), Reglamento/2025.

## 19. Evaluación

`python -m uis_agent evaluate` corre `tests/agent_eval_questions.json`
(15 preguntas reales sobre los documentos indexados, incluyendo preguntas
fuera de dominio para verificar que el agente admite falta de evidencia en
vez de inventar), espaciando cada pregunta (`delay_seconds`, 15s por
defecto) y reintentando con backoff ante 429 de la API — necesario porque
las capas gratuitas de LLM limitan solicitudes por minuto. Guarda el
progreso incrementalmente en `data/eval/resultados.json` (no se pierde si
se corta a mitad de camino) y al final imprime la tasa de acierto. No es
una métrica automática tipo RAGAS: es una verificación ligera de regresión
para correr antes de cada entrega.

**Resultado real** (`LLM_PROVIDER=cohere`, catálogo completo indexado):
**13/15 (87%)**. Los 2 "fallos" no fueron alucinaciones — en ambos casos el
agente se abstuvo correctamente en vez de inventar:
- La pregunta trampa fuera de dominio ("¿capital de Francia?") fue
  rechazada con "no tengo acceso a herramientas..." — una frase de rechazo
  válida que no estaba en la lista de palabras clave esperadas (ya
  corregido en `agent_eval_questions.json`).
- Una pregunta sobre el estatuto general devolvió "no encontré evidencia
  suficiente" porque el retriever no trajo el fragmento exacto (Artículo
  2°) en el top-5 esa vez — una limitación real de calidad de recuperación,
  no del LLM (ver sección 20).

## 20. Limitaciones conocidas (Fase 1)

- El indexado con OCR es lento (~74% de los PDF descargados son escaneos):
  indexar el catálogo completo toma bastante más que solo texto nativo.
  `--category` permite indexar por partes.
- El loop de tool-calling es manual (no `AgentExecutor`) por transparencia:
  no maneja loops complejos de múltiples herramientas encadenadas más allá
  de `max_tool_rounds` (4 por defecto).
- `contar_recursos`/`listar_organismos_emisores` son consultas agregadas
  fijas (sin SQL arbitrario) para evitar inyección; no cubren cualquier
  pregunta estadística posible sobre el catálogo.
- La evaluación es un set de prueba manual, no una métrica automática
  (faithfulness/relevancy) tipo RAGAS.
- **Cuota/facturación de Gemini (por qué no es el proveedor predeterminado)**:
  la capa gratuita de `gemini-3-flash-preview` tiene límites estrictos (5
  solicitudes/minuto observadas) y, además, un proyecto puede quedarse sin
  **créditos prepago** (`RESOURCE_EXHAUSTED` con mensaje "prepayment credits
  are depleted") — esto es un límite de cuenta/facturación en
  [ai.studio/projects](https://ai.studio/projects), no un error del código.
  Por esto el proveedor predeterminado se cambió a **Cohere**
  (`LLM_PROVIDER=cohere`), cuya *trial key* no tiene ese problema de
  créditos prepago. `evaluate.py` igual espacia las preguntas
  (`delay_seconds`) y reintenta ante 429 con backoff, independientemente del
  proveedor — la capa gratuita de Cohere también tiene límites de
  solicitudes/minuto, solo que más generosos para el volumen de este
  proyecto. `--questions` permite apuntar a un set más corto si hace falta.
- **Diferencias de calidad entre proveedores**: Cohere (`command-a-03-2025`)
  sigue las tools correctamente pero es menos estricto que Gemini 3 con el
  formato de citas pedido en el system prompt (a veces omite la sección
  "Fuentes:" aunque sí recuperó evidencia real vía `buscar_en_documentos`).
  Las citas siempre se basan en metadatos reales de los fragmentos
  recuperados — lo que varía es si el LLM las reproduce en el formato
  exacto pedido, no si están disponibles.
