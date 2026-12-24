# Contributing

## Layout

- `src/experimentiq`: the statistical engine (design, data quality, inference,
  decision). It must not import FastAPI, SQLAlchemy, or anything from `backend/`.
- `backend/`: FastAPI routes, persistence, uploads, background jobs.
- `frontend/`: React dashboard. Charts show API results or user input only.

SQLite is the default local database; Docker Compose runs PostgreSQL. After a
model change, add an Alembic revision (see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

## Statistical conventions

- The user is the default randomization and analysis unit. Event rows are
  aggregated to that unit before any test.
- Tests are two-sided unless a one-sided hypothesis was pre-registered.
- The primary metric is confirmatory. Segments and secondary findings are
  labelled exploratory unless they were pre-registered.
- `SHIP` never follows from `p < 0.05` alone; see the decision rule in the README.
- Interim looks use the sequential boundaries, not a fixed-horizon p-value.
- CUPED covariates must be measured before treatment.
- Prefer a conjugate model over MCMC when one exists.

New statistical methods need a literature reference in the docstring, a test
against SciPy, statsmodels, or a published value, and an entry in
[docs/STATISTICAL_METHODS.md](docs/STATISTICAL_METHODS.md).

## Before opening a pull request

```bash
make test    # pytest with the coverage gate, Vitest
make lint    # ruff, mypy, ESLint, tsc
make e2e     # browser tests against the real API (once: .venv/bin/playwright install chromium)
```

The coverage gate is 80%; engine modules are kept at 90% or above. Bug fixes come
with a regression test. If a change affects the simulations, rerun
`make benchmark-full` and update the numbers in the README and the validation
report. Do not commit secrets or downloaded datasets.
