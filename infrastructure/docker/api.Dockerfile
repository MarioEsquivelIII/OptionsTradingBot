# OptionPilot API + worker image.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps for psycopg/cryptography wheels are bundled; keep image lean.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev curl \
 && rm -rf /var/lib/apt/lists/*

# Install Python deps first for layer caching.
COPY pyproject.toml ./
COPY packages ./packages
COPY apps/api ./apps/api
COPY infrastructure/migrations ./infrastructure/migrations
COPY infrastructure/scripts ./infrastructure/scripts
COPY alembic.ini ./alembic.ini

# Include the optional `ai` extra so LLM_PROVIDER=openai|claude works in-container.
RUN pip install --upgrade pip && pip install -e ".[dev,ai]"

# Make the three packages importable without re-install gymnastics.
ENV PYTHONPATH=/app/packages/trading-domain:/app/packages/risk-engine:/app/apps/api

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
  CMD curl -fsS http://localhost:8000/healthz || exit 1

CMD ["uvicorn", "optionpilot.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
