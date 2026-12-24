# Validation

Acceptance criteria are declared in `experimentiq.simulation.monte_carlo.ACCEPTANCE`
before a run:

- A/A Type I error ≤ 0.08 (the nominal level is 0.05; the margin covers Monte Carlo noise)
- 95% interval coverage ≥ 0.90
- Empirical power at the planned MDE ≥ 0.70 (design target 0.80)
- CUPED variance reduction ≥ 0.10 when the pre-period correlation is 0.6
- A/B/n family-wise error rate (three arms, global null, Holm) ≤ 0.08

Repetitions per scenario (`REPETITIONS` in the same module):

| Mode | A/A | Power | CUPED | Peeking | A/B/n | Command |
| --- | --- | --- | --- | --- | --- | --- |
| quick | 500 | 200 | 100 | 400 | 400 | `make benchmark` |
| full | 2,000 | 1,000 | 500 | 2,000 | 2,000 | `make benchmark-full` |

Monte Carlo standard errors are reported for every rate. The JSON
files in `reports/` are the output of these commands; the results are discussed
in `reports/SCIENTIFIC_VALIDATION_REPORT.md`.

The test suite adds targeted checks: O'Brien-Fleming boundaries against the
gsDesign/rpact convention, the integrator against the classical Pocock and
O'Brien-Fleming constants, overall sequential Type I error by simulation,
reference comparisons with SciPy and statsmodels (`tests/test_reference_values.py`),
lower-is-better and A/B/n behaviour (`tests/test_direction_and_multi_arm.py`), the
optional PyMC model's convergence and lift recovery, and regression tests for
fixed bugs (`tests/test_regressions.py`).
