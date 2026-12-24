# API reference

Base path: `/api/v1`. Interactive OpenAPI documentation: `/docs`.

## Experiment lifecycle

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/experiments` | Create an experiment (`DRAFT`) with its metric, MDE, alpha, power, planned sample size, minimum practical effect, allocation, and guardrails |
| GET | `/experiments` | List experiments, including `latest_run_id` |
| GET | `/experiments/{id}` | Experiment detail, datasets, and audit log |
| POST | `/experiments/{id}/preregister` | Freeze and hash the plan (`DRAFT` → `PREREGISTERED`) |
| POST | `/experiments/{id}/upload` | Upload CSV or Parquet (→ `RUNNING`) |
| POST | `/experiments/{id}/map` | Override the suggested column mapping |
| POST | `/experiments/{id}/validate` | Data-quality checks; blocking findings → `INVALIDATED` |
| POST | `/experiments/{id}/analyze` | Full analysis with the frozen plan (→ `COMPLETED`) |
| GET | `/experiments/{id}/results` | Latest analysis run |
| GET | `/experiments/{id}/report?fmt=json\|markdown\|html\|csv\|pdf` | Report download |
| POST | `/experiments/{id}/archive` | Close the experiment (→ `ARCHIVED`, terminal: no further uploads or analyses) |
| POST | `/demo/seed` | Create, pre-register, and upload a synthetic demo experiment |

Pre-registration requires `planned_sample_size` and `minimum_practical_effect`,
must happen before the first upload, and can happen only once. After it, the
analysis always uses the frozen configuration; analyses of experiments that were
never pre-registered are labelled exploratory and cannot return `SHIP`.

### Direction and A/B/n fields (`POST /experiments`)

| Field | Default | Meaning |
| --- | --- | --- |
| `higher_is_better` | `true` | Direction of improvement of the primary metric; `false` for churn, refunds, latency. Frozen at pre-registration. |
| `config.alternative` | `two-sided` | `greater` (higher is better) or `less` (lower is better) for a pre-registered one-sided test; a one-sided test against the direction returns `422`. |
| `treatment_labels` | `null` | Treatment arms of an A/B/n test. If omitted, every non-control arm of `expected_allocation` is used; with no allocation, `treatment_label`. |
| `expected_allocation` | equal split | Planned share per arm; must include control and every treatment arm. |
| `config.stopping_rule` | `fixed_horizon` | `obrien_fleming` makes every analysis of a larger cumulative dataset an interim look. Needs a binary metric, one treatment arm, user-level randomization, and a two-sided test (`400` otherwise). Frozen at pre-registration. |
| `config.cuped_covariate` | `pre_experiment_revenue` | Pre-treatment numeric column used for CUPED. |
| `guardrails[].aggregation` | mean, or max for 0/1 flags | Per-user aggregation (`mean`, `sum`, `max`) of a guardrail column. |

With `obrien_fleming`, `analysis.sequential` holds the looks, the boundaries, and
the stopping reason, `analysis.frequentist.ci` is the repeated confidence interval,
and the experiment stays `RUNNING` while the decision is `CONTINUE_EXPERIMENT`.

For A/B/n experiments the analysis response adds `analysis.arms` (one row per
arm: estimate, simultaneous interval, raw and Holm p-values, guardrails, and the
arm's own decision) and `analysis.multiple_testing`; `decision.arm` names the
recommended arm and `decision.per_arm` lists every arm's decision. The detailed
fields (`analysis.frequentist`, Bayesian, CUPED, segments, causal) refer to that
arm. Estimates are always treatment minus control in natural units.

## Stateless analysis

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/design/sample-size` | Sample size, duration, and power curve (binary or continuous). `mde_absolute` is the size of the improvement; with `higher_is_better: false` the planned treatment value is baseline − MDE. `n_variants` > 2 splits α across the arms (Bonferroni). |
| POST | `/design/power` | Power for a given sample |
| POST | `/analysis/frequentist` | Two-sample test on inline records |
| POST | `/analysis/bayesian` | Beta-Binomial posterior from counts |
| POST | `/analysis/cuped` | CUPED on inline records |
| POST | `/analysis/sequential` | Group-sequential monitoring from cumulative counts (`CONTINUE`, `STOP_EFFICACY`, `STOP_HARM`, `STOP_FUTILITY`, `FINAL_NO_CROSSING`); `higher_is_better: false` makes a lower treatment rate the efficacy direction |
| POST | `/analysis/causal` | CATE learners on inline records |
| POST | `/analysis/decision` | Decision engine on supplied evidence |

## Jobs and benchmarks

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/simulation/run` | Start Monte Carlo validation; returns `202` and a job id. `mode=full` returns `403` unless `EXPERIMENTIQ_ALLOW_FULL_SIMULATION=true` |
| GET | `/jobs/{id}` | Job status and result |
| GET | `/benchmarks` | Last stored validation report |
| GET | `/health` | Liveness and version |

## Status codes

| Code | Meaning |
| --- | --- |
| 400 | Invalid input rejected by the engine (for example a baseline outside (0, 1), a missing column, or an unparseable file) |
| 404 | Unknown experiment, job, run, or report |
| 409 | Illegal lifecycle step (for example pre-registering twice, after an upload, or re-analysing an archived experiment) |
| 410 | The stored dataset file is gone; upload it again |
| 413 | Upload larger than `EXPERIMENTIQ_MAX_UPLOAD_MB` |
| 422 | Request body failed schema validation |
