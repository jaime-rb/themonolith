# syntax=docker/dockerfile:1.7

# ---------------------------------------------------------------------------
# 1. Frontend build (React + TypeScript + Vite)
# ---------------------------------------------------------------------------
FROM node:20-alpine AS frontend-build

WORKDIR /build

# Keep this layer cacheable: dependencies change far less often than source.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# 2. Frontend runtime (Nginx + static files + /api reverse proxy)
# ---------------------------------------------------------------------------
FROM nginx:1.27-alpine AS frontend

COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /build/dist /usr/share/nginx/html

EXPOSE 80

# ---------------------------------------------------------------------------
# 3. Backend runtime (FastAPI + faster-whisper)
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/home/app

# The container user mirrors the deploy user on the host, so files created in
# the bind-mounted storage directories are owned by the person who deploys.
ARG APP_UID=1000
ARG APP_GID=1000

# ffmpeg decodes the audio formats accepted by the listening and speaking
# screens; libgomp1 is required by ctranslate2 (faster-whisper's runtime).
# curl is used by the container healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        ffmpeg \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid "$APP_GID" app \
    && useradd --uid "$APP_UID" --gid app --create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r backend/requirements.txt

COPY backend backend
COPY data data
COPY scripts scripts

# These are normally bind-mounted in production, but creating them here keeps
# a plain `docker run` working and lets Docker initialise empty volumes.
RUN mkdir -p \
        /app/database \
        /app/data/audio/listening \
        /app/data/uploads/speaking \
        /models \
    && chown -R app:app \
        /app/database \
        /app/data/audio/listening \
        /app/data/uploads/speaking \
        /models

WORKDIR /app/backend

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

# One worker on purpose: SQLite and the inline transcription queue are
# process-local. Scale the host, not the worker count, unless you move to
# PostgreSQL and an external worker.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
