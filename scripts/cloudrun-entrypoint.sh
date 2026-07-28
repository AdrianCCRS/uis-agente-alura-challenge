#!/usr/bin/env bash
# Entrypoint para Google Cloud Run: un solo contenedor expone un solo
# puerto publico ($PORT, inyectado por Cloud Run). Se arranca la API
# FastAPI en segundo plano (localhost:8000, no expuesta al exterior) y
# Streamlit en primer plano en $PORT.
set -euo pipefail

export AGENT_API_URL="http://localhost:8000"

uvicorn uis_agent.api:app --host 0.0.0.0 --port 8000 &
API_PID=$!

cleanup() {
  kill "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 60); do
  curl -sf http://localhost:8000/health > /dev/null && break
  sleep 1
done

exec streamlit run src/uis_agent/ui/streamlit_app.py \
  --server.address=0.0.0.0 \
  --server.port="${PORT:-8080}" \
  --server.headless=true \
  --server.enableCORS=false \
  --server.enableXsrfProtection=false
