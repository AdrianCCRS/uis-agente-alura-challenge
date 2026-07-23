# Catálogo de fuentes administrativas UIS — Fase 0

Herramienta de descubrimiento, catalogación, verificación y priorización de
fuentes administrativas públicas de la Universidad Industrial de Santander
(UIS), como paso previo a construir un asistente administrativo basado en
RAG.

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
