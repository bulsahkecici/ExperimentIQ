# ExperimentIQ

[![CI](https://github.com/bulsahkecici/ExperimentIQ/actions/workflows/ci.yml/badge.svg)](https://github.com/bulsahkecici/ExperimentIQ/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-2447d8)
[![License: MIT](https://img.shields.io/badge/license-MIT-555)](LICENSE)

ExperimentIQ takes the raw export of an A/B test and answers one question: should
we ship this? It plans the test, checks the data, estimates the effect, and applies
a decision rule that was fixed before the data arrived.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/overview-dark.png">
  <img src="screenshots/overview.png" alt="Overview page: SHIP, conversion up 3.12 percentage points">
</picture>

A p-value alone does not answer that question. The split may be broken, the effect
may be real but too small to matter, somebody may have stopped the test on a good
day, or another metric may have paid for the win. Each of these is a check in the
code here, and any of them can stop a `SHIP`.

The project has three parts: a statistics engine in plain Python, a FastAPI service,
and a React dashboard. The engine works without the other two.

## How it works

### 1. Plan the test

Enter the baseline, the smallest effect you want to detect, and the smallest effect
worth shipping. You get the sample size, the duration, and the power curve. The plan
is then frozen and hashed, which has to happen before any data is uploaded.

![Sample size and power curve for a pre-registered experiment](screenshots/power.png)

### 2. Check the data

Upload a CSV or Parquet file and map its columns. Before any effect is estimated, the
engine looks for sample ratio mismatch, users in more than one arm, unexpected arms,
events before assignment, missing or infinite outcomes, repeated events, and unbalanced
covariates. A serious problem blocks the decision, and every result page then says that its
numbers are not evidence of an effect.

A file without rows, with a single column (often a CSV with semicolons), or without a user ID and
a variant is refused before it gets that far.

### 3. Decide

`SHIP` needs all of these:

- the plan was registered before the upload, and the planned sample was reached
  (or a boundary was crossed at one of the interim looks in the plan);
- no blocking data problem;
- a significant primary metric, after the Holm correction if there are several arms;
- a confidence interval that lies entirely above the minimum practical effect;
- every guardrail metric passes a non-inferiority test.

If any of this evidence is missing, the answer is not `SHIP`. The first valid decision
closes the experiment; adding users afterwards cannot change it.

![Decision report with guardrails and report downloads](screenshots/decision.png)

The other possible answers are `DO_NOT_SHIP`, `STOP_FOR_HARM`, `CONTINUE_EXPERIMENT`,
`INCONCLUSIVE`, and `INVALID_EXPERIMENT`. Each comes with reason codes.

The report can be downloaded as PDF, HTML, or Markdown, with the effect, guardrails, data checks,
and projection in tables, or as CSV and JSON for other programs. The History page opens the
results of every earlier experiment.

## Quick start

You need Python 3.12, [uv](https://docs.astral.sh/uv/), and Node 20 or newer.

```bash
git clone https://github.com/bulsahkecici/ExperimentIQ.git
cd ExperimentIQ
make setup
make dev
```

Open http://localhost:5173 and click **Load demo experiment**. It registers a
synthetic checkout test, uploads 13,380 users, and runs the analysis.

With Docker, `make docker-up` starts PostgreSQL, the API, and the dashboard on the
same address.

For your own data you need one row per user or per event, with a user ID, a variant
column, and a numeric outcome (0/1 for a rate). The arm labels in the plan must match
the file, and users must have been assigned to the arms at random.

## Real experiments

### Cookie Cats: a change that should not ship

A mobile game tested moving its first forced wait from level 30 to level 40 on 90,189
players. Day-7 retention was 19.0% with the old gate and 18.2% with the new one.

![Cookie Cats result: DO_NOT_SHIP, retention down 0.82 percentage points](screenshots/cookie-cats.png)

The same result from Python, without the API or the dashboard:

```bash
.venv/bin/python scripts/download_datasets.py cookie_cats
```

```python
import pandas as pd
from experimentiq.pipeline import analyze_experiment

cats = pd.read_csv("data/raw/cookie_cats.csv")
result = analyze_experiment(
    cats.rename(columns={"userid": "user_id", "version": "variant"}),
    experiment={
        "primary_metric": "retention_7",
        "control_label": "gate_30",
        "treatment_label": "gate_40",
    },
)
result["decision"]["label"]   # DO_NOT_SHIP
```

One caveat: the split is slightly uneven (44,700 vs. 45,489, SRM p = 0.009). It
passes the 0.001 threshold used here, but I would check the assignment before relying
on this result.

### Hillstrom: three arms

An e-mail test on 64,000 customers: men's e-mail, women's e-mail, or none. Both raise
site visits, and the men's e-mail does more.

| Site visits vs. no e-mail | Difference | 97.5% simultaneous CI |
| --- | --- | --- |
| Men's e-mail | +7.66 pp | +6.90 to +8.42 pp |
| Women's e-mail | +4.52 pp | +3.80 to +5.25 pp |

The engine still answers `INCONCLUSIVE`. Nobody registered a plan in ExperimentIQ
before this data existed, so a positive result only counts as exploratory.

### Upworthy: 4,873 headline tests

The news site Upworthy tested headlines on its readers and later released the results
through Cornell University. In 2024 the archive's maintainers reported that randomization had been faulty for about half a year.
The split check in this engine finds that period from the viewer counts alone:

| Tests created | Tests | Split check failed |
| --- | --- | --- |
| Before 25 June 2013 | 343 | 2.9% |
| 25 June 2013 to 10 January 2014 | 1,050 | **70.0%** |
| After 10 January 2014 | 3,480 | 0.2% |

One of the faulty tests has a headline package with twice the click rate of the original.
The engine answers `INVALID_EXPERIMENT`. The
[full report](reports/UPWORTHY_REPORT.md) also covers how often a headline made a
difference, and one result I could not explain.

Sources, licenses, and the steps to reproduce all three are in
[docs/DATASETS.md](docs/DATASETS.md).

## Can the numbers be trusted?

The engine is run on simulated experiments where the true effect is known, 10,000 for each
row. `make benchmark-full` and `make validate-decisions` reproduce this table:

| Check | Observed | Expected |
| --- | --- | --- |
| False positives when nothing changed | 5.3% | 5% |
| 95% intervals that contain the true effect | 94.7% | 95% |
| Power at the planned effect | 80.3% | 80% |
| False positives, 10 looks at a plain p-value | 19.8% | 5% |
| False positives, 10 looks with O'Brien-Fleming boundaries | 4.9% | 5% |
| False winner among 3 arms, no correction | 12.3% | 5% |
| False winner among 3 arms, Holm correction | 4.3% | 5% or less |
| `SHIP` when nothing changed | 2.4% | 2.5% |
| `SHIP` when a guardrail is exactly at its limit | 4.8% | 5% |

The 19.8% row is the reason a plan has to say in advance when interim looks happen.
The study also found a bug: on skewed revenue with 1,800 users in one arm and 200 in the other,
the t-test gave 14% false positives. Such data now get a permutation test, which gives 5.0%.

Of 26 scenarios for the whole decision, 23 pass, 2 stay unclear and 1 fails: with the same 1,800
and 200 users and a real 20% lift, the 95% interval is right in 93.4% of cases, below my limit of
94%. The [validation report](reports/V040_SCIENTIFIC_VALIDATION.md) has all of them.
The estimators are also tested against SciPy and statsmodels.

Real spending is harder than synthetic data, so the engine is also run on 4,268 customers
of a UK wholesaler (Online Retail II), split at random 5,000 times. Half of them get a
simulated 20% lift in the second row. This is a test of the engine, not an experiment the
shop ran.

| Check | Plain t-test | With CUPED |
| --- | --- | --- |
| False positives when nothing changed (target 5%) | 4.6% | 4.4% |
| Simulated 20% lift detected | 21% | 62% |

Details are in the [Online Retail II report](reports/ONLINE_RETAIL_REPORT.md).

## What the engine covers

- **Design:** sample size and power for rates and means, unequal splits, several arms
- **Tests:** two proportions (exact for small counts), Welch, Mann-Whitney, bootstrap, ratio
  metrics with the delta method, cluster-randomized tests, equivalence and non-inferiority
- **Bayesian:** Beta-Binomial and Bayesian bootstrap, with expected loss
- **Interim looks:** Lan-DeMets O'Brien-Fleming boundaries for efficacy and harm
- **Variance reduction:** CUPED and regression adjustment
- **Who responds:** segments, S/T/X/R-learners, and Qini curves, all marked exploratory
- **Metrics where lower is better**, such as churn or latency, through the whole pipeline

| Interim looks | Three arms (Hillstrom) |
| --- | --- |
| ![z-statistic against stopping boundaries](screenshots/sequential.png) | ![Every arm against control](screenshots/abn.png) |
| **Bayesian posterior** | **Experiment designer** |
| ![Posterior conversion rates](screenshots/bayesian.png) | ![Experiment designer form](screenshots/designer.png) |
| **Segments with adjusted p-values** | **Downloaded HTML report** |
| ![Effect by device type with Holm and Benjamini-Hochberg p-values](screenshots/segments.png) | ![Report with decision, effect, and guardrail tables](screenshots/report.png) |

## Code layout

```
src/experimentiq/   statistics engine; pipeline.py ties it together
backend/app/        FastAPI routes, database models, background jobs
backend/migrations/ Alembic
frontend/src/       React and TypeScript dashboard
tests/              engine and browser tests
backend/tests/      API tests
```

SQLite is used locally and PostgreSQL in Docker.

```bash
make test    # pytest with coverage, then Vitest
make lint    # ruff, mypy, ESLint, tsc
make e2e     # Playwright (first: .venv/bin/playwright install chromium)
```

## Known limits

- The engine assumes random assignment and cannot tell when it did not happen.
- Users who were assigned but never logged are only noticed if you give the assignment counts.
- There is no login, so do not put the API on the public internet.
- Background jobs live in the API process and are lost on restart.
- Interim looks work for two arms and a yes/no metric only.

The full list is in [docs/LIMITATIONS.md](docs/LIMITATIONS.md), and planned work is in
[ROADMAP.md](ROADMAP.md).

## Documentation

- [Statistical methods](docs/STATISTICAL_METHODS.md) and the [formulas behind them](docs/MATHEMATICAL_FOUNDATIONS.md), with references
- [Designing an experiment](docs/EXPERIMENT_DESIGN.md)
- [Architecture](docs/ARCHITECTURE.md), [API reference](docs/API_REFERENCE.md), and [deployment](docs/DEPLOYMENT.md)
- [FAQ](docs/FAQ.md): why the main statistical choices were made

## License

[MIT](LICENSE). The public datasets keep their own terms.
