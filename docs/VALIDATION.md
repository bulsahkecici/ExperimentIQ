# Validation

There are two simulation studies. Both use data whose true effect is known.

| Study | What it runs | Command | Output |
| --- | --- | --- | --- |
| Methods | One estimator at a time | `make benchmark`, `make benchmark-full` | `reports/validation_quick.json`, `reports/validation_full.json` |
| Decisions | The whole pipeline, from the user table to the label | `make validate-decisions` | `reports/validation_decisions.json` |

The results are in `reports/SCIENTIFIC_VALIDATION_REPORT.md` (methods) and
`reports/V040_SCIENTIFIC_VALIDATION.md` (decisions).

## Acceptance criteria

The limits are constants in `experimentiq.simulation.criteria`. They are set before a run and
are not changed afterwards.

| Quantity | Limit | Nominal |
| --- | --- | --- |
| Type I error, family-wise error | ≤ 6% | 5% |
| Coverage of 95% intervals | ≥ 94% | 95% |
| `SHIP` without a real or practical benefit | ≤ 3% | 2.5% |
| `SHIP` with a guardrail exactly at its margin | ≤ 6% | 5% |
| `STOP_FOR_HARM` without harm | ≤ 6% | 5% |
| `SHIP` when evidence is missing | ≤ 1% | 0% |
| Power | within 2 points of the design | |
| CUPED variance reduction | within 2 points of ρ² | |

A rate is compared through its 99% Clopper-Pearson interval, not through the point estimate:

- `PASS`: the whole interval is inside the limit.
- `FAIL`: the whole interval is outside.
- `INSUFFICIENT_PRECISION`: the limit lies inside the interval. This is not a pass.

In the decision study a scenario that is unclear after 10,000 repetitions is run once more with
40,000. There is no further extension.

Quick mode has too few repetitions to confirm these limits. It shows that the code runs and that
nothing is badly wrong; most of its checks end as `INSUFFICIENT_PRECISION`.

## Repetitions

| Mode | Methods | Decisions |
| --- | --- | --- |
| quick | 100 to 500 per scenario | see `REPETITIONS` in `decision_suite.py` |
| full | 10,000 per scenario | 10,000 per scenario, 40,000 if unclear, 5,000 for missing evidence |

`make case-studies` repeats the error-rate and power checks on real customer spending and
runs the split check on a public archive of headline tests. The results are in
`reports/ONLINE_RETAIL_REPORT.md` and `reports/UPWORTHY_REPORT.md`.

## Tests

The test suite adds targeted checks: O'Brien-Fleming boundaries against the
gsDesign/rpact convention, the integrator against the classical Pocock and
O'Brien-Fleming constants, overall sequential Type I error by simulation,
reference comparisons with SciPy and statsmodels (`tests/test_reference_values.py`),
lower-is-better and A/B/n behaviour (`tests/test_direction_and_multi_arm.py`), the
optional PyMC model's convergence and lift recovery, and regression tests for
fixed bugs. The tests for each bug of version 0.4.0 are listed in
`reports/V040_REGRESSION_TEST_REPORT.md`.
