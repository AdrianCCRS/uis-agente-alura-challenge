# syntax=docker/dockerfile:1

# Imagen ligera de Python 3.12, sin Conda dentro del contenedor: el entorno
# canonico del proyecto es Docker; Conda es solo para desarrollo local.
#
# Multi-stage: la etapa "builder" instala las dependencias (con versiones
# fijadas por pyproject.toml) en un venv que luego se copia, sin arrastrar
# herramientas de compilacion a la imagen final.

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir .


FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="uis-catalog" \
      org.opencontainers.image.description="Fase 0: catalogo de fuentes administrativas publicas de la UIS" \
      org.opencontainers.image.source="https://uis.edu.co"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:${PATH}" \
    UIS_CONFIG_DIR=/app/config \
    UIS_DATA_DIR=/app/data \
    UIS_DATABASE_URL=sqlite:////app/data/catalog/uis_sources.db

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 uiscatalog \
    && useradd --uid 1000 --gid uiscatalog --shell /bin/bash --create-home uiscatalog

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

COPY --chown=uiscatalog:uiscatalog src ./src
COPY --chown=uiscatalog:uiscatalog config ./config
COPY --chown=uiscatalog:uiscatalog pyproject.toml README.md ./

RUN mkdir -p /app/data/catalog /app/data/downloads /app/data/exports /app/data/logs \
    && chown -R uiscatalog:uiscatalog /app/data

VOLUME ["/app/data"]

USER uiscatalog

HEALTHCHECK --interval=5m --timeout=10s --start-period=10s --retries=3 \
    CMD python -c "from uis_catalog.settings import get_settings; get_settings()" || exit 1

ENTRYPOINT ["python", "-m", "uis_catalog"]
CMD ["--help"]
