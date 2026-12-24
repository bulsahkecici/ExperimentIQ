# Scientific validation report

Runs from 2026-12-22, seed 42:

- Full mode: `reports/validation_full.json` (`make benchmark-full`, 64.5 s)
- Quick mode: `reports/validation_quick.json` (`make benchmark`, 11.9 s)

Both runs are deterministic: rerunning either command reproduces the JSON
exactly, apart from the runtime and memory fields.

Acceptance criteria are declared in code before the run
(`experimentiq.simulation.monte_carlo.ACCEPTANCE`). Every figure below is a
Monte Carlo estimate; the standard error (MC SE) is reported next to it.

## Full mode

### A/A test (two-proportion z-test, baseline 12%, 1,500 users, 2,000 repetitions)

| Metric | Value | MC SE | Criterion | Result |
| --- | --- | --- | --- | --- |
| Type I error (α = 0.05) | 0.0485 | 0.0048 | ≤ 0.08 | pass |
| 95% CI coverage | 0.9510 | 0.0048 | ≥ 0.90 | pass |
| Bias of the effect estimate | −0.00018 | | | |
| RMSE | 0.0167 | | | |

### Power at the planned MDE (baseline 10%, +3 pp, 1,772 users per arm, 1,000 repetitions)

| Metric | Value | MC SE |
| --- | --- | --- |
| Analytic power | 0.800 | |
| Empirical power | 0.794 | 0.013 |
| Bias of the effect estimate | −0.00032 | |

Empirical power is within one MC SE of the analytic design value.

### CUPED under the null (ρ = 0.6, 800 units, 500 repetitions)

| Metric | Value | MC SE |
| --- | --- | --- |
| Mean variance reduction | 0.358 | |
| Adjusted Type I error | 0.048 | 0.010 |
| Adjusted 95% CI coverage | 0.952 | 0.010 |

The theoretical variance reduction for ρ = 0.6 is ρ² = 0.36.

### Peeking versus group-sequential monitoring (null, 400 users per arm, 10 equally spaced looks, 2,000 repetitions)

| Stopping rule | Type I error | MC SE |
| --- | --- | --- |
| Single fixed-horizon test at the end | 0.045 | 0.005 |
| Stop at the first look with p < 0.05 (naive peeking) | 0.193 | 0.009 |
| Lan-DeMets O'Brien-Fleming boundaries at the same looks | 0.048 | 0.005 |

Naive peeking roughly quadruples the false-positive rate. The sequential
boundaries keep it at the nominal level while allowing early stopping.

### A/B/n under the global null (three treatment arms and control, 500 users per arm, 2,000 repetitions)

| Metric | Value | MC SE | Criterion | Result |
| --- | --- | --- | --- | --- |
| Family-wise error rate, Holm-adjusted | 0.0445 | 0.0046 | ≤ 0.08 | pass |
| Family-wise error rate, unadjusted | 0.122 | 0.007 | | |
| Joint coverage of the Bonferroni 98.3% intervals | 0.953 | 0.005 | | |

Testing three arms without adjustment gives a false winner in about one
experiment in eight. Holm keeps the family-wise rate at the nominal level; it is
slightly conservative because the comparisons share the control group.

## Quick mode

Smaller runs for a fast check (500 / 200 / 100 / 400 / 400 repetitions):

| Scenario | Value | MC SE |
| --- | --- | --- |
| A/A Type I error | 0.050 | 0.010 |
| A/A 95% CI coverage | 0.952 | 0.010 |
| Empirical power at MDE (analytic 0.80) | 0.835 | 0.026 |
| CUPED variance reduction | 0.362 | |
| CUPED adjusted Type I error | 0.050 | 0.022 |
| Naive peeking Type I error | 0.175 | 0.019 |
| O'Brien-Fleming Type I error | 0.040 | 0.010 |
| A/B/n family-wise error rate, Holm | 0.053 | 0.011 |
| A/B/n family-wise error rate, unadjusted | 0.130 | 0.017 |

## Scope and caveats

- All scenarios use synthetic data with known ground truth from
  `experimentiq.simulation.generator`.
- Normal-approximation tests are validated at the sample sizes above; very small
  samples or rare events need exact methods.
- The optional PyMC model is tested separately (convergence and lift recovery);
  the EconML path is not validated.
