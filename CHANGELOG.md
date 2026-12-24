# Changelog

## 0.3.0 (2026-12-22)

First public release.

- **Design:** sample size, power, and duration for binary and continuous metrics;
  pre-registration that freezes and hashes the plan before the first upload.
- **Data quality:** sample ratio mismatch at the randomization unit, unexpected or
  missing arms, conflicting assignments, leakage, missing outcomes, text in
  numeric columns.
- **Inference:** z-test, Welch, Mann-Whitney, bootstrap, delta-method ratio and
  cluster estimators, non-inferiority and TOST, Beta-Binomial and Bayesian
  bootstrap, CUPED and CUPAC, meta-learners and AIPW.
- **A/B/n tests:** every arm against control with Holm-adjusted p-values and
  Bonferroni-simultaneous intervals.
- **Interim looks:** O'Brien-Fleming boundaries from exact Lan-DeMets alpha
  spending, with repeated confidence intervals.
- **Decision engine:** a pre-registered rule with a minimum practical effect,
  guardrails, and support for lower-is-better metrics.
- **Platform:** FastAPI service, React dashboard, reports in five formats, SQLite
  or PostgreSQL with Alembic, Docker Compose.
- **Validation:** Monte Carlo checks of error rates, coverage, and power;
  reference tests against SciPy and statsmodels; examples on the Hillstrom e-mail
  and Cookie Cats game data.
