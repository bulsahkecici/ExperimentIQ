# Security

ExperimentIQ is a local analysis tool. It has **no authentication or
authorization**; run it on a trusted machine or behind an authenticating proxy.

Measures in place:

- Uploads are limited by `EXPERIMENTIQ_MAX_UPLOAD_MB`, restricted to CSV and
  Parquet, and stored under a server-generated, content-addressed file name
  (`exp{id}_{sha256}.ext`); user-supplied file names never become paths.
- Request bodies are validated with Pydantic; inline record payloads are capped.
- Engine validation errors return HTTP 400 without stack traces.
- Regression adjustment rejects column names that are not plain identifiers,
  because formula strings are evaluated by patsy.
- Full Monte Carlo validation is disabled over HTTP by default
  (`EXPERIMENTIQ_ALLOW_FULL_SIMULATION=false`).
- CORS is restricted to configured origins, without credentials.
- Both Docker images run as non-root users (the API as uid 10001, nginx as
  uid 101), and Docker Compose publishes ports on 127.0.0.1 only. The UI is
  served by nginx with `server_tokens off`, `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
- HTML reports are rendered with Jinja2 autoescaping, so experiment names and
  hypotheses cannot inject markup or scripts into a downloaded report.
- `.env` and raw datasets are gitignored. The Compose PostgreSQL credentials are
  for local use only.
- CI runs `pip-audit` and `npm audit` as advisory checks. As of
  2026-12-22 npm reports no vulnerabilities and pip-audit reports one advisory
  without a fixed release, CVE-2026-137940 in Pillow 13.0.0 (an integer
  overflow in `ImageMath` divide/modulo on crafted TIFF input). Pillow is only a
  transitive dependency of the PDF report writer; ExperimentIQ never opens
  user-supplied images or calls `ImageMath`.
