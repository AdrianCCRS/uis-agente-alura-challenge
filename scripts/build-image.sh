#!/usr/bin/env bash
# Construye la imagen Docker del catalogo UIS con un tag dado.
#
# Uso:
#   scripts/build-image.sh [tag]
#
# Ejemplos:
#   scripts/build-image.sh                    # usa el tag por defecto (0.1.0)
#   scripts/build-image.sh 0.2.0
#   scripts/build-image.sh $(git rev-parse --short HEAD)
#
# No contiene ni requiere ningun dato especifico de OCI (OCID, region,
# namespace, usuario, token). Para publicar la imagen en OCI Container
# Registry, ver el README > "Preparacion para OCI".

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

IMAGE_NAME="uis-catalog"
TAG="${1:-0.1.0}"

echo "Construyendo ${IMAGE_NAME}:${TAG} desde ${PROJECT_ROOT}"

docker build \
  --file "${PROJECT_ROOT}/Dockerfile" \
  --tag "${IMAGE_NAME}:${TAG}" \
  --tag "${IMAGE_NAME}:latest" \
  "${PROJECT_ROOT}"

echo "Imagen construida: ${IMAGE_NAME}:${TAG} (y ${IMAGE_NAME}:latest)"
echo
echo "Para probarla localmente:"
echo "  docker run --rm -v \"\$(pwd)/data:/app/data\" -v \"\$(pwd)/config:/app/config:ro\" ${IMAGE_NAME}:${TAG} --help"
