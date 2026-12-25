FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH=/app/.venv/bin:$PATH \
    EXPERIMENTIQ_DATABASE_URL=sqlite:///./data/experimentiq.db

WORKDIR /app
# The exact versions and hashes of uv.lock, in their own layer.
COPY pyproject.toml uv.lock README.md LICENSE alembic.ini ./
RUN uv sync --frozen --no-dev --extra postgres --no-install-project --no-cache

COPY src ./src
COPY backend ./backend
COPY reports/validation_quick.json reports/validation_full.json ./reports/
RUN uv sync --frozen --no-dev --extra postgres --no-editable --no-cache \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /app/data/uploads \
    && chown -R app:app /app/data

USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
