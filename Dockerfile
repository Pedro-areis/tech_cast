# syntax=docker/dockerfile:1
# Imagem multi-stage: o estágio "builder" tem o uv e instala as dependências num venv; o
# estágio final só copia o venv pronto (sem uv, sem cache, sem compilador). Nada aqui é
# específico de arquitetura: as imagens-base são multi-arch (linux/arm64 e linux/amd64).

# ---- estágio 1: build (uv oficial + Python 3.12) ----
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Primeiro só as dependências (camada em cache enquanto pyproject/uv.lock não mudam).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Depois o código do projeto, instalado no venv (não editável: o venv é copiado sozinho).
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ---- estágio 2: runtime ----
FROM python:3.12-slim-bookworm AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg tzdata \
    && rm -rf /var/lib/apt/lists/*

# Usuário sem root. O UID/GID deve bater com o dono da pasta ./data do host (ver compose).
ARG APP_UID=1000
ARG APP_GID=1000
RUN groupadd --gid "${APP_GID}" app \
    && useradd --uid "${APP_UID}" --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY config ./config
COPY scripts ./scripts

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:////app/data/techcast.db \
    AUDIO_DIR=/app/data/audio \
    LOCKS_DIR=/app/data/locks \
    NEWS_FEEDS_FILE=/app/config/feeds.toml

# O volume ./data entra aqui em tempo de execução; a pasta existe e é do usuário "app".
RUN mkdir -p /app/data && chown app:app /app/data
USER app
EXPOSE 8000
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
