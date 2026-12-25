# Architecture

```
CSV / Parquet ──► FastAPI /api/v1 ──► experimentiq engine ──► decision + report
                     │                        │
              SQLite / PostgreSQL        CLI (experimentiq)
                     │
               React dashboard
```

| Layer | Path | Responsibility |
| --- | --- | --- |
| Engine | `src/experimentiq` | Design, data quality, inference, sequential monitoring, decision. No web dependencies. |
| API | `backend/app` | HTTP, persistence, uploads, lifecycle, background jobs. Calls the engine. |
| UI | `frontend` | React + TypeScript dashboard. Renders API results and user inputs only. |
| Migrations | `backend/migrations` | Alembic schema for PostgreSQL (SQLite can auto-create tables locally). |

## Experiment lifecycle

The API enforces these transitions (HTTP 409 otherwise):

```
DRAFT ──preregister──► PREREGISTERED ──upload──► RUNNING ──analyze──► COMPLETED
  │                                                 │                    │
  └──upload (exploratory)──► RUNNING                └──► INVALIDATED ◄───┘
                                                    any state ──► ARCHIVED (terminal)
```

- Pre-registration is allowed once, only from `DRAFT`, and only before any data
  are uploaded. It requires a planned sample size and a minimum practical effect.
- The pre-registration freezes the analysis configuration (`FROZEN_KEYS` in
  `backend/app/api/routes.py`): primary metric and type, randomization unit,
  labels, planned allocation, alpha, minimum practical effect, planned sample
  size, stopping rule, guardrails. Every analysis uses the frozen copy.
- Experiments analysed without a pre-registration are labelled exploratory and
  can never receive a `SHIP` decision.
- A pre-registered experiment is concluded by its first valid decision other than
  `CONTINUE_EXPERIMENT`. Later uploads are stored, but only the same data can be
  analysed again (`backend/app/services/history.py`).
- Uploads are stored under a SHA-256 content hash; the hash is the data version
  recorded in every report. The hash is checked whenever a file is read.

## Design decisions

1. **Independent scientific engine.** The engine is a plain Python package that
   can be used from notebooks or the CLI without the API.
2. **SQLite by default, PostgreSQL in Compose.** The local demo needs no Docker.
   Compose runs PostgreSQL with Alembic migrations applied before the API starts.
3. **Conjugate Bayes first.** Binary metrics use exact Beta-Binomial updating;
   continuous metrics use the Bayesian bootstrap. PyMC (optional extra) fits a normal model by NUTS and reports R-hat, ESS, and divergences.
4. **Causal learners in scikit-learn.** S/T/X/R-learners and AIPW are implemented
   in-tree; EconML's causal forest is used only when that extra is installed.
5. **Group-sequential, not always-valid.** Interim looks use exact Lan-DeMets
   O'Brien-Fleming boundaries. Repeated fixed-horizon peeking is demonstrated as
   a failure mode, not offered as a stopping rule.
6. **Frequentist rule for the decision.** The pre-registered frequentist rule
   decides; Bayesian expected loss is an optional risk constraint, never a
   second chance to declare success.
7. **Background jobs in process.** Monte Carlo validation runs as a FastAPI
   background task with an in-memory registry. A multi-worker deployment would
   need an external queue.
