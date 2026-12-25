# Scientific validation report: methods

Runs from 2026-12-25, version 0.4.0, seed 42:

- Full mode: `reports/validation_full.json` (`make benchmark-full`, about 1 minute)
- Quick mode: `reports/validation_quick.json` (`make benchmark`), a check that the code works

This report covers single methods. The error rates of the whole decision rule are in
`reports/V040_SCIENTIFIC_VALIDATION.md`. Rerunning a command reproduces the JSON exactly, apart
from the runtime and memory fields.

The limits are set in `experimentiq.simulation.criteria` before the run. A check passes only if
the whole 99% Monte Carlo interval is inside the limit (`docs/VALIDATION.md`). All scenarios
below have 10,000 repetitions.

| Check | Observed | 99% interval | Limit | Result |
| --- | --- | --- | --- | --- |
| A/A test, Type I error | 5.26% | 4.70 to 5.86% | ≤ 6% | pass |
| A/A test, coverage of the 95% interval | 94.74% | 94.14 to 95.30% | ≥ 94% | pass |
| Power at the planned effect (design 80.0%) | 80.26% | 79.22 to 81.28% | 78 to 82% | pass |
| CUPED, variance reduction (theory: 0.36) | 0.358 | SE 0.0003 | 0.34 to 0.38 | pass |
| CUPED, Type I error | 5.09% | 4.54 to 5.68% | ≤ 6% | pass |
| CUPED, coverage | 94.91% | 94.32 to 95.46% | ≥ 94% | pass |
| O'Brien-Fleming boundaries, 10 looks | 4.93% | 4.39 to 5.51% | ≤ 6% | pass |
| Three arms, family-wise error with Holm | 4.34% | 3.83 to 4.89% | ≤ 6% | pass |
| Three arms, joint coverage | 95.66% | 95.11 to 96.17% | ≥ 94% | pass |

For comparison, without the correction:

| Procedure | False positives |
| --- | --- |
| Stop at the first of 10 looks with p < 0.05 | 19.76% (SE 0.40) |
| One test at the end | 4.85% (SE 0.21) |
| Three arms without adjustment | 12.28% (SE 0.33) |

Bias and RMSE of the estimated difference: −0.00005 and 0.0169 in the A/A test, 0.00009 and
0.0108 in the power scenario.

## Designs

- **A/A:** two-proportion test, baseline 12%, 1,500 users.
- **Power:** baseline 10%, +3 points, 1,772 users per arm.
- **CUPED:** no effect, correlation 0.6 with the earlier period.
- **Looks:** no effect, 400 users per arm, 10 equally spaced looks.
- **Three arms:** no effect, 500 users per arm. Holm is slightly conservative because the
  comparisons share the control group.

## Scope

- All data are synthetic. Checks on real spending are in `ONLINE_RETAIL_REPORT.md`.
- Small samples, rare events, skewed revenue, clusters and guardrails are covered by the decision
  study.
- The optional PyMC model is tested separately (convergence and lift recovery). The EconML path
  is not validated.
