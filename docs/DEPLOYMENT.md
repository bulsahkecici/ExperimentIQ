# Deployment

## Local (SQLite)

```bash
make setup          # uv sync + npm ci
make dev            # API on :8010 and UI on :5173; Ctrl+C stops both
```

Or separately: `make api` and `make ui`. Ports are configurable:
`make dev API_PORT=8020 UI_PORT=5180`. Tables are created automatically in
`data/experimentiq.db`.

## Docker Compose (PostgreSQL)

```bash
make docker-up      # db + backend (:8000) + production UI (nginx, :5173)
```

- The backend applies Alembic migrations (`alembic upgrade head`) before
  starting and runs with `EXPERIMENTIQ_AUTO_CREATE_SCHEMA=false`.
- The UI image (`frontend/Dockerfile`) is a multi-stage build: Node builds the
  static bundle, and an unprivileged nginx (`frontend/nginx.conf`) serves it on
  port 8080 inside the container. nginx proxies `/api/` to `backend:8000`, so the
  browser talks to one origin and no CORS is involved. Client-side routes fall
  back to `index.html`; hashed assets are cached for a year and `index.html` is
  never cached. The proxy accepts uploads up to 55 MB (the API limit is 50 MB).
- The UI responds with `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  and `Referrer-Policy: no-referrer`.
- Host ports can be changed if they are taken:
  `EXPERIMENTIQ_API_PORT=18000 EXPERIMENTIQ_UI_PORT=15173 EXPERIMENTIQ_DB_PORT=15432 make docker-up`.
- Ports are published on 127.0.0.1 only, because the API has no authentication.
- Uploads live in the `uploads` volume.

## Database migrations

```bash
EXPERIMENTIQ_DATABASE_URL=postgresql+psycopg://... make migrate
```

After changing `backend/app/models/entities.py`, generate a revision with
`alembic revision --autogenerate -m "..."`. `backend/tests/test_migrations.py`
fails if the migrations and models diverge.

## Logs

The API logs every completed or failed analysis run to standard error. Set
`EXPERIMENTIQ_LOG_LEVEL` to `DEBUG`, `INFO` (default), `WARNING`, or `ERROR`.

Do not commit `.env`.
