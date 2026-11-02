# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30 AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"
COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /uvx /bin/
WORKDIR /app

# Development: dev dependencies included; docker-compose mounts the source over /app.
FROM base AS dev
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--timeout-keep-alive", "75"]

FROM base AS prod
# Fails closed: production settings refuse the dev secret key, console email and http URLs.
ENV ENVIRONMENT=production
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project --no-dev
COPY . .
RUN rm -rf tests && useradd --system --no-create-home app
USER app
EXPOSE 8000
# Keep idle connections open longer than the web server's proxy does (Node closes idle
# sockets after 5 s, the same as uvicorn's default): otherwise the proxy can send a request on
# a connection uvicorn just closed, and the user gets a 500 ("socket hang up").
# --no-access-log: the access log would write webhook and link secrets from the URL path.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-access-log", "--timeout-keep-alive", "75"]
