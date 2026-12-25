# Version 0.4.0: bug fix report

Reviewed version: 0.3.0 (commit `bf6cf49`). Every reported problem was first reproduced on that
version with a script or a failing test, then fixed, then run again. "Before" and "After" below
are outputs of the same inputs on the two versions.

Two more faults were found on the way: BUG-012 by the simulation study and BUG-013 by a test for
BUG-009.

| ID | Severity | Problem | Reproduced | Status |
| --- | --- | --- | --- | --- |
| BUG-001 | P0 | `SHIP` from four users | yes | PASS |
| BUG-002 | P0 | NaN for lower-is-better binary guardrails | yes | PASS |
| BUG-003 | P0 | Missing interval counts as confirmed | yes | PASS |
| BUG-004 | P0 | Missing expected loss counts as acceptable | yes | PASS |
| BUG-005 | P1 | Guardrail without a result counts as passed | yes | PASS |
| BUG-006 | P1 | Interim looks and concluded experiments can be changed | yes | PASS |
| BUG-007 | P1 | Guardrails ignore cluster randomization | yes | PASS |
| BUG-008 | P1 | Unusable data reach the decision | yes | PARTIAL |
| BUG-009 | P1 | Outcome and assignment accepted as covariates | yes | PARTIAL |
| BUG-010 | P1 | Validation limits too loose | yes | PASS |
| BUG-011 | High | Vulnerable dependency hidden by CI | yes | PARTIAL |
| BUG-012 | P1, new | t-test on skewed metrics with unequal arms | yes | PARTIAL |
| BUG-013 | P2, new | Holdout split shares its random stream with the demo data | yes | PASS |

`PARTIAL` means that the reported cases are fixed but a part of the problem cannot be detected
from the data, or waits for a release by somebody else. The "Remaining" line says which part.

## BUG-001: SHIP from a very small sample

- **Severity:** P0. **Files:** `frequentist/proportions.py`, `frequentist/risk_difference.py`
  (new), `frequentist/continuous.py`, `sequential/monitor.py`, `pipeline.py`,
  `decision/engine.py`.
- **Cause:** The z-test warned about small counts, but nothing read the warning. The Wald
  interval has zero width when each arm has only one outcome, so the practical threshold was
  "confirmed" with certainty.

| Input | Before | After |
| --- | --- | --- |
| Control `[0, 0]`, treatment `[1, 1]` | `SHIP`, p = 0.0455, CI [1.00, 1.00] | `INCONCLUSIVE`, p = 0.333 (Fisher), CI [−0.78, 1.00] |
| 0/300 against 6/300, threshold 0.1 pp | `SHIP`, p = 0.014, CI [0.4, 3.6] pp | `INCONCLUSIVE`, p = 0.030 (Fisher), CI [−0.8, 4.7] pp |

- **Method:** If the smallest *expected* cell of the 2 × 2 table is at least 5, the pooled z-test
  is used with the score interval of Mee, whose variance is estimated under each tested
  difference (Farrington and Manning). At a difference of zero this variance is the pooled one,
  so test and interval agree. Otherwise the p-value is Fisher's. Fisher's test conditions on the
  margins and belongs to the odds ratio; under "no difference" the odds ratio is 1 exactly when
  the risk difference is 0, so the p-value is valid for both. The *interval* must describe the
  risk difference, so it is not the odds-ratio interval: it combines Clopper-Pearson limits of
  the two rates at level 1 − α/4 per side. By the Bonferroni inequality it covers with at least
  1 − α. Newcombe's hybrid interval was considered. It is shorter, but its coverage can fall
  below the nominal level and it is not the inversion of the test.
- **Means** with fewer than 30 units per arm are reported and cannot `SHIP`.
- **Tests:** `tests/test_small_sample_inference.py`. Error rate and coverage of small designs are
  computed by enumerating every possible table, not by simulation.
- **Remaining:** The exact interval is conservative (99.96% coverage at a 0.2% base rate).
  Fisher's test and the interval are separate constructions and can disagree near the limit;
  `SHIP` needs both.
- **Status:** PASS

## BUG-002: lower-is-better binary guardrail

- **Severity:** P0. **Files:** `frequentist/equivalence.py`, `decision/guardrails.py`.
- **Cause:** The metric was multiplied by −1. Events became 0/−1, and p(1 − p) with a negative p
  is a negative variance.

| Refund rate, margin 2 pp | Before | After |
| --- | --- | --- |
| 10% → 5% | p = NaN, CI [NaN, NaN], neither safe nor harmful | −5.0 pp, CI [−7.0, −3.1], p = 3·10⁻⁹, non-inferior |
| 5% → 10% | p = NaN, CI [NaN, NaN], no harm reported | +5.0 pp, CI [3.1, 7.0], p = 0.995, harm |

- **Method:** The complement 1 − Y replaces −Y. It stays a 0/1 variable with the same variance,
  and P(1 − Y_T) − P(1 − Y_C) = −(p_T − p_C). The test is the score test of
  H₀: difference ≤ −margin with the variance restricted to that difference. Small counts use an
  exact bound.
- **Tests:** `tests/test_guardrail_inference.py` (refund, churn, error rate, equal rates, no
  events, only events, small samples, comparison with statsmodels, error rate by enumeration).
- **Remaining:** none known.
- **Status:** PASS

## BUG-003: missing confidence interval

- **Severity:** P0. **File:** `decision/engine.py`.
- **Cause:** `ci_ok` started as `True` and was only changed if a lower bound existed.

| Interval, with p = 0.001 | Before | After |
| --- | --- | --- |
| none, no lower bound, or no upper bound | `SHIP` | `INCONCLUSIVE`, `MISSING_CONFIDENCE_INTERVAL` |
| infinite, or lower above upper | `SHIP` | `INCONCLUSIVE`, `INVALID_CONFIDENCE_INTERVAL` |
| lower bound NaN | `INCONCLUSIVE`, `CRITERIA_NOT_MET` | `INCONCLUSIVE`, `INVALID_CONFIDENCE_INTERVAL` |

- **Method:** The rule now collects reasons against `SHIP`; a required value that is absent, not
  finite or malformed is such a reason. For lower-is-better metrics the upper bound is compared
  with −MPE. The same check covers the p-value and the estimate.
- **Tests:** `tests/test_decision_fail_closed.py`. In the simulation study 0 of 5,000
  experiments with a removed interval ended in `SHIP`.
- **Remaining:** none known.
- **Status:** PASS

## BUG-004: missing Bayesian expected loss

- **Severity:** P0. **Files:** `decision/engine.py`, `pipeline.py`, `backend/app/api/routes.py`.
- **Cause:** The limit was only compared if a loss existed.

| Expected loss, with a limit of 0.01 | Before | After |
| --- | --- | --- |
| no Bayesian result | `SHIP` | `INCONCLUSIVE`, `MISSING_BAYESIAN_EVIDENCE` |
| NaN or negative | `SHIP` | `INCONCLUSIVE`, `INVALID_EXPECTED_LOSS` |
| 0.001 | `SHIP` | `SHIP` |

- **Method:** An expected loss is the mean of a non-negative quantity, so a negative or non-finite
  value proves an error upstream. Ratio metrics and clustered experiments have no Bayesian model
  here; a plan that asks for one is rejected when it is registered, and
  `UNSUPPORTED_BAYESIAN_METRIC` is given if it reaches the decision.
- **Tests:** `tests/test_decision_fail_closed.py`; 0 of 5,000 `SHIP` in the simulation study.
- **Remaining:** none known.
- **Status:** PASS

## BUG-005: guardrail without a result

- **Severity:** P1. **Files:** `decision/engine.py`, `decision/guardrails.py`, `pipeline.py`.
- **Cause:** `g.get("non_inferior", True)`.

| Guardrail result | Before | After |
| --- | --- | --- |
| no `non_inferior` field | `SHIP`, `GUARDRAILS_OK` | `INCONCLUSIVE`, `GUARDRAIL_RESULT_MISSING` |
| `non_inferior: None` | `INCONCLUSIVE`, "failed" | `INCONCLUSIVE`, `GUARDRAIL_RESULT_MISSING` |

- **Method:** The planned guardrails are matched by name with the results. "None planned" and
  "planned but not evaluated" have different reason codes.
- **Tests:** `tests/test_decision_fail_closed.py`.
- **Remaining:** none known.
- **Status:** PASS

## BUG-006: integrity of interim looks

- **Severity:** P1. **Files:** `sequential/schedule.py`, `sequential/integrity.py`,
  `backend/app/services/history.py` (new); `sequential/monitor.py`, `pipeline.py`,
  `design/preregistration.py`, `backend/app/api/routes.py`, `frontend/src/pages/Designer.tsx`.
- **Cause:** Only the total number of users was compared between looks, and a decision did not
  close the experiment.

| Second upload | Before | After |
| --- | --- | --- |
| Same size, other data | `SHIP` | rejected: a look cannot be replaced |
| Other users | `CONTINUE_EXPERIMENT` | rejected: earlier users are missing |
| One arm shrinks | `SHIP` | rejected |
| Conversions disappear | `SHIP` | rejected |
| New data after an efficacy stop | `INCONCLUSIVE` replaces `SHIP` | rejected |
| Fixed plan, more users after `INCONCLUSIVE` | `SHIP` | HTTP 409, experiment is concluded |

- **Method:** Growing a fixed sample after each unclear result is repeated testing: with four
  extensions 11.2% of 1,000 null experiments reached p < 0.05 at least once. Alpha spending
  allows any look times that do not depend on the results. The times are therefore part of the
  frozen plan (tolerance 5 points of the sample). Guardrails are tested at every look, so they
  use the one-sided level of the same spending function.
- **Tests:** `backend/tests/test_api_sequential_integrity.py`,
  `tests/test_clusters_and_data_validity.py`. Simulated `SHIP` without benefit when an analyst
  chooses the look times by the results: 2.7%.
- **Remaining:** A sample may exceed the plan by 10% (late arrivals). An analyst who uses this
  on purpose gets a Type I error of about 5.8%, which the study could not separate from the 6%
  limit. The estimate after an early stop is biased away from zero. The server cannot know about
  analyses outside it.
- **Status:** PASS

## BUG-007: guardrails in cluster-randomized experiments

- **Severity:** P1. **Files:** `decision/guardrails.py`, `frequentist/equivalence.py`,
  `frequentist/ratio.py`, `pipeline.py`, `data_quality/checks.py`.
- **Cause:** The primary metric was analysed by cluster, guardrails by user.

| | Before | After |
| --- | --- | --- |
| Units per arm in the guardrail (20 clusters of 50 users) | 1,000 | 20 |
| Guardrail wrongly passed with the truth at the margin (nominal 5%) | 20% (60 experiments) | 5.2% (10,000 experiments) |
| 201 users without a cluster | analysed | `INVALID_EXPERIMENT`, `missing_randomization_unit` |

- **Method:** Users of one cluster are correlated, so the variance of an arm mean is larger than
  σ²/n by about 1 + (m − 1)ρ. The ratio of cluster totals is linearized (delta method), its
  variance comes from the clusters, and the t distribution uses Welch-Satterthwaite degrees of
  freedom.
- **Tests:** `tests/test_clusters_and_data_validity.py`, with unequal cluster sizes, clustered
  ratio metrics and a comparison with a cluster-robust regression.
- **Remaining:** At least 10 clusters per arm are required. With exactly 10 the Type I error is
  5.6% [5.3%, 5.9%], slightly above nominal.
- **Status:** PASS

## BUG-008: data quality and missing outcomes

- **Severity:** P1. **Files:** `data_quality/checks.py`, `data_quality/schema.py`,
  `frequentist/ratio.py`, `decision/guardrails.py`, `pipeline.py`.
- **Cause:** The checks looked only at the primary column of a user table. Rows with a missing
  part of a ratio were dropped without a message.

| Input | Before | After (`INVALID_EXPERIMENT`) |
| --- | --- | --- |
| Numerator or denominator missing for 300 treatment users | `SHIP` | `missing_values` |
| Negative denominator | `SHIP` | `invalid_metrics` |
| Infinite denominator | `DO_NOT_SHIP` | `infinite_values` |
| One infinite revenue | `INCONCLUSIVE` | `infinite_values` |
| 600 revenue events repeated, no true effect | `SHIP`, +2.98 per user | `duplicate_events` |
| 60 of 2,000 assigned treatment users not in the file, `assigned_counts` given | `SHIP` | `missing_assigned_units` |
| The same without `assigned_counts` | `SHIP` | **`SHIP`** |

- **Method:** Intention to treat needs every assigned user. A missing outcome is not a zero, and
  dropping it is only harmless if it is missing at random in both arms. A zero denominator of a
  single user is valid, because only the total has to be positive.
- **Tests:** `tests/test_clusters_and_data_validity.py`.
- **Remaining:** The last row. If the file does not contain the lost users and nobody gives the
  counts of the assignment log, a loss of a few percent cannot be seen. A loss of 400 of 2,000 is
  caught by the split test. Repeated events with another timestamp and no `event_id` are not
  recognised either.
- **Status:** PARTIAL

## BUG-009: leakage in causal models

- **Severity:** P1. **Files:** `data_quality/covariates.py` (new), `causal/learners.py`,
  `causal/evaluation.py`, `variance_reduction/cupac.py`, `cuped.py`, `regression.py`,
  `backend/app/api/routes.py`.
- **Cause:** Only the name prefix `post_` was checked.

| Input, true effect 0.30 | Before | After |
| --- | --- | --- |
| CUPAC with a rescaled copy of the outcome | estimate 0.01, p = 0.07 | rejected: copy of the outcome |
| CATE learner with the same copy | average effect −0.004 | rejected |
| CUPAC with the assignment as a feature | accepted | rejected |
| Uplift of a group with one arm | 0.0 | no estimate |

- **Method:** A covariate that contains the outcome absorbs the effect. The check rejects the
  outcome, the assignment, copies of either, `post_*` names, and columns measured after the
  assignment if the time is given. It warns if the arms differ in a covariate. Learners can use
  the known assignment probability, report missing overlap, and need both arms in the holdout.
  Uplift and calibration carry standard errors and intervals, and all results are marked
  exploratory.
- **Tests:** `tests/test_causal_leakage.py`.
- **Remaining:** Without measurement times, a post-treatment column with another name that the
  treatment barely moves is accepted. The intervals do not include the fitting of the model. The
  EconML path is not tested.
- **Status:** PARTIAL

## BUG-010: acceptance criteria of the validation

- **Severity:** P1. **Files:** `simulation/criteria.py`, `simulation/decision_suite.py` (new),
  `simulation/monte_carlo.py`, `cli.py`.
- **Cause:** Wide limits compared with a point estimate, and `p_value or 1`, which turns a
  p-value of 0 into 1.

| | Before | After |
| --- | --- | --- |
| Type I error, family-wise error | ≤ 8% | ≤ 6% |
| Coverage | ≥ 90% | ≥ 94% |
| Power | ≥ 70% | within 2 points of the design |
| Repetitions | 500 to 2,000 | 10,000, or 40,000 if unclear |
| Compared value | point estimate | 99% Clopper-Pearson interval |
| p = 0 | not a rejection | a rejection |

- **Method:** At a true rate of 5%, 10,000 repetitions have a standard error of 0.22 points, so
  the 99% interval (±0.6) fits under the limit of 6%. With the old 500 repetitions it is ±2.5.
- **Order of events:** The limits were committed (`f7b2c27`) before the first full run and have
  not been changed. That run failed one scenario, which became BUG-012. The final run fails
  another one, which was added with the fix and is reported there.
- **Tests:** `tests/test_simulation_criteria.py`.
- **Remaining:** Scenarios that stay unclear are reported as `INSUFFICIENT_PRECISION`, not as
  passed. See `V040_SCIENTIFIC_VALIDATION.md`.
- **Status:** PASS

## BUG-011: vulnerable dependency

- **Severity:** High. **Files:** `scripts/audit_dependencies.py`, `scripts/audit_exceptions.json`
  (new), `.github/workflows/ci.yml`, `Dockerfile`.
- **Cause:** `continue-on-error` in CI, and a Docker image that resolved its own versions.
- **Before:** The audit ended with exit code 1 and CI was green. **After:** CI fails on high,
  critical and unrated advisories in shipped packages, and on every other advisory without a
  dated exception. The image is installed from `uv.lock`.
- **Tests:** `tests/test_dependency_audit.py`.
- **Remaining:** The advisory is valid and **still open**, because no fixed Pillow has been
  released. A second one (LightGBM, optional extra) was found. Details are in
  `V040_SECURITY_REPORT.md`.
- **Status:** PARTIAL

## BUG-012: skewed metrics with unequal arms (new)

- **Severity:** P1. **Files:** `frequentist/skewness.py` (new), `frequentist/continuous.py`,
  `equivalence.py`, `ratio.py`, `risk_difference.py`, `proportions.py`, `decision/engine.py`,
  `pipeline.py`.
- **Found by:** the first full simulation run, scenario `unequal_revenue`.
- **Cause:** The mean of 200 skewed values is itself skewed. In a difference of equal arms the
  skewness cancels, in unequal arms it does not.

| A/A tests, revenue with 10% buyers | Before | After |
| --- | --- | --- |
| 1,800 control, 200 treatment: Type I error | 14.2% | 5.0% |
| the same: coverage of the 95% interval | 85.8% | 94.9% |
| 200 control, 1,800 treatment: `SHIP` | 15% (60 of 400) | 2.5% (994 of 40,000) |
| Guardrail on cost, truth at the margin: passed (nominal 5%) | 19% (76 of 400) | 6.0% (24 of 400) |
| 1,800 control, 200 treatment, real lift of 20%: coverage | 84.5% | **93.4%, limit 94%** |

- **Method:** By the Edgeworth expansion, one tail of a nominal 2.5% test is wrong by about
  0.085·g, where g is the skewness of the difference in means. For |g| > 1/√355 = 0.053 (half a
  percentage point) the reference distribution of the Welch statistic comes from random
  reassignments. The test is exact if both arms have the same distribution (Janssen, 1997) and
  asymptotically valid for unequal ones, because the statistic is studentized (Chung and Romano,
  2013). Rates use the same idea with the known skewness of a binomial and switch to the exact
  test. A skewness correction of the t-test (Hall) was tried first and was not enough: 12.6%
  instead of 13.6% in the affected tail.
- **Tests:** `tests/test_skewed_metrics.py`; all 13 fail on the code before the fix.
- **Remaining:** If the treatment also changes the spread, the test is approximate. The scenario
  `unequal_revenue_threshold` therefore **fails** its coverage limit. The interval then tends to
  end below the true gain; the false `SHIP` rate is 2.4% and passes. In trial runs with lifts
  between −30% and +50% single tails lay between 1% and 6% (nominal 2.5%). Ratio
  metrics have no such fallback and cannot `SHIP` in this situation. Levels below 0.1% per side
  are not supported.
- **Status:** PARTIAL

## BUG-013: holdout split of the causal learners (new)

- **Severity:** P2. **File:** `causal/learners.py`.
- **Cause:** The split drew from the same seed and in the same way as the generator of the demo
  data. With seed 42 the holdout contained exactly the treated users, and the uplift curve of
  the demo was 0.0 everywhere.
- **After:** The split uses its own random stream and is stratified by arm.
- **Tests:** `test_holdout_is_independent_of_the_seed_that_made_the_data` and
  `test_holdout_needs_both_arms`.
- **Remaining:** none known.
- **Status:** PASS
