# Version 0.4.0: scientific validation of the decision

The whole pipeline is run on simulated experiments whose true effect is known: from the user
table through the data checks, the test, the guardrails and the interim looks to the label. This
measures what matters to a user of the tool, for example how often a useless change is shipped.

- Command: `make validate-decisions`, engine 0.4.0, seed 42
- Output: `reports/validation_decisions.json`
- 26 scenarios, 10,000 experiments each (40,000 where the first result was unclear, 5,000 for
  missing evidence)
- Limits and their reasons: `docs/VALIDATION.md`

**23 scenarios pass, 2 are unclear and 1 fails.** The limits were committed before the first run
and have not been changed.

- **Fails:** `unequal_revenue_threshold`. The 95% interval contains the true effect in 93.4% of
  the experiments, and the limit is 94%. The false `SHIP` rate of the same scenario is 2.4% and
  passes.
- **Unclear:** `few_clusters` and `extension_within_tolerance`. After 40,000 experiments the limit
  is still inside the interval. This is not a pass.
- In no scenario is the false `SHIP` rate shown to be above its limit.

## Results

All rates are percentages with the 99% Monte Carlo interval in brackets. The status compares this
interval with the limit, not the estimate. A dash means that the quantity does not exist in the
scenario.

### Decisions

| Scenario | Experiments | False `SHIP` | False `STOP_FOR_HARM` | Status |
| --- | --- | --- | --- | --- |
| `aa_binary` | 10,000 | 2.36 [1.99, 2.78] | 0.00 [0.00, 0.05] | PASS |
| `practical_threshold` | 10,000 | 2.30 [1.93, 2.71] | 0.00 [0.00, 0.05] | PASS |
| `positive_effect` | 10,000 | – | 0.00 [0.00, 0.05] | PASS |
| `rare_events` | 10,000 | 0.02 [0.00, 0.09] | 0.00 [0.00, 0.05] | PASS |
| `small_samples` | 10,000 | 0.80 [0.59, 1.06] | 0.00 [0.00, 0.05] | PASS |
| `unequal_allocation` | 10,000 | 0.09 [0.03, 0.20] | 0.00 [0.00, 0.05] | PASS |
| `heavy_tailed_revenue` | 10,000 | 1.84 [1.51, 2.21] | 0.00 [0.00, 0.05] | PASS |
| `zero_inflated_revenue` | 10,000 | 2.46 [2.08, 2.89] | 0.00 [0.00, 0.05] | PASS |
| `unequal_revenue` | 10,000 | 2.31 [1.94, 2.73] | 0.00 [0.00, 0.05] | PASS |
| `small_revenue` | 10,000 | 2.13 [1.78, 2.53] | 0.00 [0.00, 0.05] | PASS |
| `ratio_metric` | 40,000 | 2.47 [2.28, 2.68] | 0.00 [0.00, 0.01] | PASS |
| `clustered` | 40,000 | 2.59 [2.39, 2.80] | 0.00 [0.00, 0.01] | PASS |
| `few_clusters` | 40,000 | 2.81 [2.60, 3.03] | 0.00 [0.00, 0.01] | INSUFFICIENT_PRECISION |
| `cluster_guardrail` | 10,000 | 5.21 [4.65, 5.81] | 5.16 [4.61, 5.76] | PASS |
| `multiple_guardrails` | 10,000 | 4.78 [4.25, 5.36] | 5.12 [4.57, 5.71] | PASS |
| `many_arms` | 10,000 | 2.32 [1.95, 2.74] | 0.00 [0.00, 0.05] | PASS |
| `missing_ci` | 5,000 | 0.00 [0.00, 0.11] | 0.00 [0.00, 0.11] | PASS |
| `missing_bayesian` | 5,000 | 0.00 [0.00, 0.11] | 0.00 [0.00, 0.11] | PASS |
| `sequential_null` | 10,000 | 2.45 [2.07, 2.88] | 0.49 [0.33, 0.70] | PASS |
| `sequential_threshold` | 10,000 | 0.04 [0.01, 0.13] | 0.00 [0.00, 0.05] | PASS |
| `sequential_guardrail` | 10,000 | 0.15 [0.07, 0.28] | 0.16 [0.08, 0.29] | PASS |
| `outcome_dependent_looks` | 40,000 | 2.68 [2.48, 2.89] | 0.34 [0.27, 0.43] | PASS |
| `extension_within_tolerance` | 40,000 | 2.89 [2.68, 3.11] | 0.00 [0.00, 0.01] | INSUFFICIENT_PRECISION |
| `extension_beyond_plan` | 10,000 | 2.01 [1.67, 2.40] | 0.00 [0.00, 0.05] | PASS |
| `unequal_revenue_small_control` | 40,000 | 2.48 [2.29, 2.69] | 0.00 [0.00, 0.01] | PASS |
| `unequal_revenue_threshold` | 40,000 | 2.37 [2.18, 2.58] | 0.00 [0.00, 0.01] | FAIL |

### Estimates and tests

Bias and RMSE are in the units of the metric (rates as fractions, revenue in currency).

| Scenario | Bias ± SE | RMSE | Type I error | Power | Coverage |
| --- | --- | --- | --- | --- | --- |
| `aa_binary` | −0.00006 ± 0.00013 | 0.0134 | 4.9 [4.3, 5.5] | – | 95.1 [94.5, 95.7] |
| `practical_threshold` | −0.00015 ± 0.00010 | 0.00989 | – | 52.5 [51.2, 53.8] | 95.0 [94.5, 95.6] |
| `positive_effect` | −0.00026 ± 0.00011 | 0.0107 | – | 79.3 [78.3, 80.4] | 94.9 [94.3, 95.5] |
| `rare_events` | −0.00001 ± 0.00002 | 0.00199 | 0.5 [0.3, 0.7] | – | 100.0 [99.9, 100.0] |
| `small_samples` | 0.00038 ± 0.00166 | 0.166 | 2.7 [2.3, 3.2] | – | 98.4 [98.0, 98.7] |
| `unequal_allocation` | 0.00010 ± 0.00016 | 0.0162 | 3.9 [3.4, 4.4] | – | 99.8 [99.6, 99.9] |
| `heavy_tailed_revenue` | 0.00827 ± 0.0197 | 1.974 | 3.8 [3.3, 4.3] | – | 96.2 [95.7, 96.7] |
| `zero_inflated_revenue` | 0.00306 ± 0.00294 | 0.294 | 5.0 [4.4, 5.6] | – | 95.0 [94.4, 95.6] |
| `unequal_revenue` | −0.0252 ± 0.0323 | 3.231 | 5.0 [4.4, 5.6] | – | 94.9 [94.3, 95.5] |
| `small_revenue` | −0.0784 ± 0.0966 | 9.664 | 4.4 [3.9, 4.9] | – | 95.6 [95.1, 96.1] |
| `ratio_metric` | 0.00002 ± 0.00006 | 0.0129 | 4.9 [4.6, 5.2] | – | 95.1 [94.8, 95.4] |
| `clustered` | 0.00005 ± 0.00013 | 0.0267 | 5.2 [4.9, 5.5] | – | 94.8 [94.5, 95.1] |
| `few_clusters` | −0.00016 ± 0.00019 | 0.0380 | 5.6 [5.3, 5.9] | – | 94.4 [94.1, 94.7] |
| `cluster_guardrail` | 0.00032 ± 0.00028 | 0.0279 | – | 100.0 [99.9, 100.0] | 94.1 [93.4, 94.7] |
| `multiple_guardrails` | −0.00044 ± 0.00012 | 0.0115 | – | 100.0 [99.9, 100.0] | 94.9 [94.3, 95.5] |
| `many_arms` | – | – | 4.5 [3.9, 5.0] | – | 95.5 [95.0, 96.1] |
| `missing_ci` | – | – | – | – | – |
| `missing_bayesian` | – | – | – | – | – |
| `sequential_null` | −0.00193 ± 0.00011 | 0.0114 | 2.9 [2.5, 3.4] | – | 97.0 [96.6, 97.4] |
| `sequential_threshold` | 0.00251 ± 0.00013 | 0.0134 | – | 83.5 [82.5, 84.4] | 97.8 [97.4, 98.1] |
| `sequential_guardrail` | 0.00323 ± 0.00021 | 0.0216 | – | 100.0 [99.9, 100.0] | 99.8 [99.6, 99.9] |
| `outcome_dependent_looks` | −0.00176 ± 0.00006 | 0.0115 | 3.0 [2.8, 3.2] | – | 97.0 [96.7, 97.2] |
| `extension_within_tolerance` | 0.00001 ± 0.00007 | 0.0132 | 5.8 [5.5, 6.1] | – | 94.2 [93.9, 94.5] |
| `extension_beyond_plan` | 0.00008 ± 0.00012 | 0.0120 | 6.9 [6.2, 7.6] | – | 93.1 [92.4, 93.8] |
| `unequal_revenue_small_control` | 0.00935 ± 0.0166 | 3.326 | 4.9 [4.6, 5.2] | – | 95.0 [94.7, 95.3] |
| `unequal_revenue_threshold` | −0.00185 ± 0.0196 | 3.924 | – | 7.1 [6.8, 7.5] | 93.4 [93.1, 93.7] |

Notes on reading the tables:

- `positive_effect` has a real benefit, so a `SHIP` there is correct. Its rate is the power.
- In `cluster_guardrail` and `multiple_guardrails` the primary metric improves a lot and one
  guardrail is exactly at its margin. `SHIP` counts as false there, and the nominal rate is 5%.
- In `many_arms` the Type I error is the family-wise error: any false finding in any arm. Bias and
  RMSE are not given because there are two comparisons.
- `practical_threshold` and the two scenarios with "threshold" in the name have a true effect equal
  to the practical minimum. Power there means p < 0.05, not `SHIP`.
- The bias in the scenarios with interim looks comes from stopping early.
- `extension_beyond_plan` has a Type I error of 6.9%. This is the raw test, and it has no limit in
  the study, because the engine is judged by its label in this scenario.

## The failed scenario

Treatment has 200 users and control 1,800. Revenue is heavily skewed, and treatment multiplies it
by 1.2. The permutation test is exact if both arms have the same distribution. Here they do not.

| 95% interval, same design | Contains the truth | Entirely below the truth | Entirely above |
| --- | --- | --- | --- |
| t-test, as in 0.3.0 (40,000) | 84.5% | 15.4% | 0.1% |
| Permutation test (8,000) | 93.8% | 4.0% | 2.2% |
| Nominal | 95% | 2.5% | 2.5% |

These rows come from a separate run with other random numbers, made to find the cause.

- **Consequence:** The errors are on one side. The interval sometimes ends below the true gain, so
  a gain can be underestimated. An interval above the truth, which leads to a false `SHIP`, is as
  rare as it should be.
- **What was tried:** Centering each arm before the reassignment gave the same result (4.0% and
  2.1%). No tested method reached the limit, so the scenario stays failed.
- **Advice:** Use arms of similar size for skewed metrics.

## The unclear scenarios

| Scenario | Quantity | Observed | Limit |
| --- | --- | --- | --- |
| `few_clusters` | False `SHIP` | 2.81% [2.60, 3.03] | ≤ 3% |
| `extension_within_tolerance` | Type I error | 5.84% [5.54, 6.15] | ≤ 6% |
| `extension_within_tolerance` | Coverage | 94.16% [93.85, 94.46] | ≥ 94% |
| `extension_within_tolerance` | False `SHIP` | 2.89% [2.68, 3.11] | ≤ 3% |

- With 10 clusters per arm the t approximation is slightly too optimistic. More clusters help:
  with 20 the scenario passes.
- The second one is an analyst who uses the 10% tolerance for late arrivals on purpose, whenever
  the result is not yet significant.

## Comparison with the first run

The first full run had 24 scenarios: 20 passed, 3 were unclear and 1 failed. The failure led to
BUG-012. After the fix the same random data were used again, and two scenarios were added.

| Scenario | Quantity | First run | Now |
| --- | --- | --- | --- |
| `unequal_revenue` | Type I error | 14.2% | 5.0% |
| `unequal_revenue` | Coverage | 85.8% | 94.9% |
| `unequal_revenue` | False `SHIP` | 0.1% | 2.3% |
| `unequal_allocation` | False `SHIP` | 3.1% (unclear) | 0.1% |
| `unequal_allocation` | Coverage | 95.1% | 99.8% |

- The low `SHIP` rate of `unequal_revenue` in the first run was not a good sign. Nearly all its
  errors were false losses. With the small arm on the other side they were false wins: 60 of 400.
- `unequal_allocation` now uses the exact method. The price is a wider interval than necessary.
- The other 22 scenarios gave the same results as before.

### What the scenarios are

| Scenario | Description |
| --- | --- |
| `aa_binary` | A/A test, 10% baseline, 1,000 users per arm |
| `practical_threshold` | True effect equal to the practical threshold (2 points), 2,000 per arm |
| `positive_effect` | 3-point effect on a 10% baseline, 1,772 per arm (planned power 80%) |
| `rare_events` | A/A test, 0.2% baseline, 1,000 per arm |
| `small_samples` | A/A test, 30% baseline, 15 users per arm |
| `unequal_allocation` | A/A test, 5% baseline, 1,800 control and 200 treatment users |
| `heavy_tailed_revenue` | A/A revenue, 10% buyers, log-normal orders (sigma 1.4), 1,000 per arm |
| `zero_inflated_revenue` | A/A revenue, 3% buyers, log-normal orders (sigma 0.8), 1,000 per arm |
| `unequal_revenue` | A/A revenue, 10% buyers (sigma 1.4), 1,800 control and 200 treatment users |
| `small_revenue` | A/A revenue, all users buy (sigma 1.0), 40 per arm |
| `ratio_metric` | A/A clicks per visit, 1,000 users per arm |
| `clustered` | Null effect, 20 clusters per arm with 20 to 119 users |
| `few_clusters` | Null effect, 10 clusters per arm, the smallest number that can SHIP |
| `cluster_guardrail` | Large benefit, 20 clusters per arm, guardrail exactly at its margin |
| `multiple_guardrails` | Large benefit, three guardrails, one exactly at its margin |
| `many_arms` | Three arms without any effect, 800 per arm |
| `missing_ci` | Strong evidence with a missing or broken interval |
| `missing_bayesian` | Strong evidence, expected-loss limit, missing or broken Bayesian result |
| `sequential_null` | Null effect, five planned looks, 2,000 per arm |
| `sequential_threshold` | True effect equal to the practical threshold, five planned looks |
| `sequential_guardrail` | Large benefit, five planned looks, guardrail exactly at its margin |
| `outcome_dependent_looks` | Null effect, no schedule: the analyst looks again soon after promising results |
| `extension_within_tolerance` | Null effect, fixed horizon extended to 110% when interim results are not significant |
| `extension_beyond_plan` | Null effect, fixed horizon extended to 150% when interim results are not significant |
| `unequal_revenue_small_control` | A/A revenue, 10% buyers (sigma 1.4), 200 control and 1,800 treatment users |
| `unequal_revenue_threshold` | True revenue lift of 20%, equal to the practical threshold, 1,800 and 200 users |

## What this does not show

- All data are synthetic, and each scenario is one design. Other sample sizes, base rates or
  distributions can behave differently, above all very skewed metrics.
- A pass means that the rate is inside the limit, not that it equals the nominal value.
- 26 scenarios with several checks each were tested. The 99% intervals are not adjusted for that.
- CUPED, segments and causal models are not part of the decision and not part of this study.
