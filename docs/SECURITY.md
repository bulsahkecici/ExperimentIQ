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
- Stored datasets and pre-registrations are compared with their SHA-256 before they
  are used.
- The Docker image installs the exact versions and hashes of `uv.lock`.

## Dependency audit

CI fails on a vulnerable dependency (`scripts/audit_dependencies.py` and
`npm audit --audit-level=high`). For the packages in the Docker image, HIGH, CRITICAL and
unrated advisories always fail. A LOW or MODERATE one needs an entry in
`scripts/audit_exceptions.json` with a reason and an expiry date. The entry stops working
when a fixed release appears. Packages of the optional extras need an entry for any
severity.

Open on 2026-12-25, both without a fixed release:

| Advisory | Package | Severity | Why it is accepted until 2027-02-28 |
| --- | --- | --- | --- |
| CVE-2026-137940 | Pillow 13.0.0 (via ReportLab) | MODERATE, 5.7 | `ImageMath` division on a crafted image can crash the process. The application opens no images and never loads `ImageMath`; a test checks this. The fix is merged for 13.1.0. |
| CVE-2026-92786 | LightGBM 4.7.0 (via EconML) | HIGH | Needs a crafted model file. Only the optional `causal` extra installs it; the image and CI do not. |
