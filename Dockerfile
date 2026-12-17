# syntax=docker/dockerfile:1.7
# One Python image, three targets: api, robots, mock-erp.

FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app:/app/mock-erp
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
RUN useradd --create-home --uid 10001 app

FROM base AS api
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY core core
COPY db db
COPY docai docai
COPY llm llm
COPY api api
COPY scripts scripts
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

FROM base AS robots
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/* \
    && chmod -R o+rx /ms-playwright
COPY core core
COPY db db
COPY robots robots
RUN mkdir -p /app/artifacts && chown app /app/artifacts
USER app
CMD ["python", "-m", "robots.worker"]

FROM base AS mock-erp
COPY mock-erp mock-erp
RUN mkdir -p /app/data && chown app /app/data
USER app
EXPOSE 8100
ENV ERP_DB_PATH=/app/data/corpreg.sqlite3
CMD ["uvicorn", "mock_erp.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8100"]
