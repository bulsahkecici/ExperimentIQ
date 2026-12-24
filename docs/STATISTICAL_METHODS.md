# Statistical methods

Each method lists the estimand, assumptions, and when not to use it. All
confirmatory inference runs at the randomization unit after event rows are
aggregated.

## Two-proportion z-test

- **Estimand:** difference in conversion rates.
- **Test:** pooled standard error; **interval:** unpooled Wald interval.
- **Missing outcomes** are dropped before counting, so n, successes, and rates
  refer to the same units. Missing primary outcomes block the decision in the
  quality checks because attrition can bias the comparison.
- **Do not use:** on event rows when randomization is by user; with very small
  counts (use Fisher's exact test).
- Reference: Fleiss, Levin, Paik, *Statistical Methods for Rates and Proportions*.

## Welch t-test, Mann-Whitney, permutation

- Welch compares means without assuming equal variances (Welch, 1947).
- Mann-Whitney estimates stochastic superiority, not a median difference
  (Fay and Proschan, 2010).
- Permutation tests use add-one smoothing for Monte Carlo p-values.

## Ratio metrics (delta method)

For R = ΣN / ΣD per arm, the variance is linearized at the unit level
(Deng, Knoblich, Lu, KDD 2018). Used for `metric_type="ratio"` with
`ratio_numerator` / `ratio_denominator` columns.

## Direction of the primary test

`higher_is_better` (default `true`) is frozen with the plan. Estimates are always
reported as treatment minus control in natural units; the decision rule works
on the *improvement*, which is that difference for higher-is-better metrics and
its negative for lower-is-better metrics (churn, refunds, latency). The minimum
practical effect is the required improvement, so for a lower-is-better metric
SHIP requires the whole interval of the difference to lie below
−MPE. Bayesian probabilities of superiority and expected losses, sequential
efficacy and harm boundaries, and business projections (units avoided) are
oriented the same way. In the designer the MDE is an improvement size; for a
lower-is-better metric the planned treatment value is baseline − MDE.

The primary test is two-sided unless a one-sided test in the direction of
improvement was pre-registered (`greater` for higher-is-better, `less` for
lower-is-better); a one-sided test pointing the other way is rejected. A
one-sided test at level α is reported with the 1 − 2α interval, whose relevant
bound is the one-sided 1 − α confidence bound, so the interval and the p-value
always agree.

## A/B/n experiments

With more than one treatment arm (`treatment_labels`, or an allocation with more
than two arms), each arm is compared with control by the same primary test. The
family of K comparisons is controlled at α:

- p-values are Holm-adjusted (step-down, FWER α, uniformly more powerful than
  Bonferroni);
- each interval has level 1 − α/K (Bonferroni), so the K intervals cover jointly
  with probability at least 1 − α. The interval is conservative relative to the
  Holm test, so an arm can be Holm-significant while its interval still includes
  the practical threshold; SHIP needs both;
- the sample-size design splits α the same way (Bonferroni), so the planned power
  is kept.

Every arm gets its own decision (guardrails, Bayesian loss, practical threshold).
If at least one arm meets the full SHIP rule, the arm with the largest estimated
improvement among them is recommended. Otherwise the overall label is the most
serious arm-level outcome (invalid data, then harm, then an incomplete sample,
then inconclusive; `DO_NOT_SHIP` only if every arm is `DO_NOT_SHIP`). Segments and
causal estimates are exploratory and computed for the recommended (or leading)
arm. A Monte Carlo check with three arms under the global null gives a
family-wise error rate of 0.0445 ± 0.0046 with Holm, against 0.122 without
adjustment (`reports/SCIENTIFIC_VALIDATION_REPORT.md`).

## Ratio metrics

The delta method linearizes the ratio of sums. Individual units may have a zero
denominator (for example users without orders); only a positive total is
required.

## Cluster randomization

When `randomization_unit` is not `user_id` (for example `cluster_id`), the
pipeline sums the metric and counts users per cluster and compares the ratio of
totals with the delta method, so clusters, not users, are the independent units.
The SRM test counts clusters as well, and a cluster that contains both variants
blocks the analysis.

## Non-inferiority and TOST

- A one-sided test at level α corresponds to a two-sided interval at level
  1 − 2α. Both functions report that interval (90% for α = 0.05) with Welch
  degrees of freedom, so the interval and the decision always agree.
- Non-inferiority: lower bound > −margin. Equivalence (TOST): interval inside
  (−margin, +margin).
- Margins must be pre-specified.

## Guardrails

Each pre-registered guardrail is a non-inferiority test on a unit-level metric.
Any numeric column can be used. Columns outside the standard schema are averaged
per user (0/1 flags use the maximum) unless the guardrail sets `aggregation` to
`mean`, `sum`, or `max`. Users with no recorded value are left out of the test;
they are not counted as zero.

- `non_inferior`: the one-sided test rejects "worse by at least `margin`".
- `harm`: the whole 1 − 2α interval lies beyond −margin. Harm stops the
  experiment (`STOP_FOR_HARM`); failing to show non-inferiority blocks `SHIP`.
- `higher_is_better: false` flips the direction for metrics such as latency.

## CUPED and CUPAC

Y_adj = Y − θ(X − E[X]) with θ = Cov(Y, X) / Var(X), estimated with
cross-fitting (Deng, Xu, Kohavi, Walker, WSDM 2013, DOI 10.1145/2433396.2433413).
The covariate must be measured before treatment. The engine rejects obviously
post-treatment names (`post_*`, the outcome itself) but cannot verify timing.
As a guard it tests the covariate for balance between arms: treatment cannot
move a genuine pre-treatment covariate, so a difference at p < 0.001 is reported
as a warning that the covariate may be post-treatment (or that randomization is
broken). CUPED is reported next to the primary test and never replaces it in
the decision.

## Sequential testing

Two-sided symmetric O'Brien-Fleming-type boundaries from the Lan-DeMets spending
function, with α/2 spent on each side: α(t) = 2·[2 − 2Φ(z₁₋α/₄ / √t)]. This is
the convention of gsDesign (`sfLDOF`), rpact (`asOF`) and SAS PROC SEQDESIGN.
Boundaries are computed exactly by recursive numerical integration of the joint
distribution of the interim Z statistics (see `MATHEMATICAL_FOUNDATIONS.md`).
For five equally spaced looks at α = 0.05 they are 4.877, 3.357, 2.680, 2.290,
2.031. `tests/test_regressions.py` checks these values, checks that the
integrator reproduces the classical Pocock and O'Brien-Fleming constants, and
verifies by simulation that the overall Type I error is α.

- Crossing the upper boundary: `STOP_EFFICACY`. Crossing the lower boundary:
  `STOP_HARM`.
- An optional non-binding futility rule (signed z below a threshold from 50%
  information) can be disabled.
- When a sequential result is supplied, significance comes from the boundary at
  every look, including the last one (whose boundary is above 1.96); the
  fixed-horizon p-value is descriptive only.
- Reaching the planned maximum without a crossing returns `FINAL_NO_CROSSING`.

To use the boundaries in an experiment, pre-register it with
`stopping_rule: "obrien_fleming"`. Each analysis of a larger cumulative dataset is
then one look, at information fraction n / planned n; repeating the analysis on
the same data does not add a look, and data that fail the quality checks take
none. The timing of the looks must not depend on the results. The reported
interval is the repeated confidence interval, estimate ± b_k · SE with the
boundary b_k of the current look (Jennison and Turnbull, 2000, chapter 9), so
the practical threshold is also applied to a valid interval at an early stop. If
enrolment runs past the planned size, that look spends the remaining alpha and
the correlation between looks uses the actual sample sizes.

## Multiple testing

Bonferroni and Holm control the FWER; Benjamini-Hochberg controls the FDR.
Segment scans report every segment with Holm and BH adjustments and are labelled
exploratory unless pre-registered. Multi-arm sample sizes split α across the
treatment-versus-control comparisons (Bonferroni).

## Bayesian analysis

- Binary: conjugate Beta-Binomial with prior sensitivity (uniform, Jeffreys,
  weakly informative).
- Continuous and revenue: Bayesian bootstrap (Rubin, 1981), computed in chunks
  so memory stays bounded for large samples; a two-part summary for
  zero-inflated revenue.
- Posterior probabilities are not p-values and do not control Type I error.

## Causal learners

S/T/X/R-learners and cross-fitted AIPW estimate CATE or ATE on an honest
holdout. Individual treatment effects are not observed. Results are exploratory.

## Decision rule

`SHIP` requires all of the following; otherwise the reason codes say which
condition failed:

1. Data-quality checks pass (no SRM, no conflicting assignments, no leakage,
   no missing primary outcomes, planned arms all populated).
2. A frozen pre-registration exists.
3. An explicit minimum practical effect (MPE) was registered.
4. The planned sample size was reached, or a sequential efficacy boundary was
   crossed.
5. The primary effect is statistically significant and its confidence interval
   lower bound exceeds the MPE.
6. Every guardrail is shown non-inferior.
7. Optional: Bayesian expected loss below a registered threshold.

A significant negative effect is `DO_NOT_SHIP`; a sequential harm crossing or a
guardrail harm is `STOP_FOR_HARM`.
