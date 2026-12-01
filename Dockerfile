# Stage 1: Build and unit-test the React frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm test && npm run build

# Stage 2: Minimal Python runtime serving API + built frontend
FROM python:3.14-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HARBOURLINE_ENV=local-synthetic \
    DEMO_MODE=false \
    HARBOURLINE_AI_MODE=off

WORKDIR /app

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip uninstall -y setuptools wheel pip \
    && rm -rf /usr/local/lib/python*/ensurepip /usr/local/bin/pip*

COPY backend/ ./backend/
COPY evaluation/ ./evaluation/
COPY docs/ ./docs/
COPY --from=frontend-builder /src/frontend/dist ./frontend/dist

RUN addgroup --system harbourline && adduser --system --ingroup harbourline harbourline \
    && mkdir -p /app/.local \
    && chown -R harbourline:harbourline /app \
    && chmod 0700 /app/.local

VOLUME ["/app/.local"]
EXPOSE 8000

USER harbourline

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["python", "-m", "backend.app", "--port", "8000", "--db", "/app/.local/harbourline.sqlite3"]
