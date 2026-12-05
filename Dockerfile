# =============================================================================
# ShortlistAI - multi-stage image
#   Stage 1 builds the React frontend (Node), Stage 2 runs the API (Python).
#   Only the built static files cross over, so Node never reaches production.
# =============================================================================

# ---- Stage 1: build the frontend --------------------------------------------
FROM node:22-alpine AS frontend-builder
WORKDIR /app/frontend

# Copy the manifests first so this layer is cached until dependencies change.
COPY frontend/package.json frontend/package-lock.json ./
# npm ci installs exactly what the lockfile says and fails if it is out of sync.
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ---- Stage 2: runtime --------------------------------------------------------
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Run as an unprivileged user. Files stay root-owned and read-only to it.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser
USER 10001

EXPOSE 8000

# Docker marks the container unhealthy if this fails; Compose and Jenkins use it.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

# One worker on purpose: WebSocket connections live in this process's memory.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
