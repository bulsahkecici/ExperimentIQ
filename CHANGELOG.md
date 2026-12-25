# Changelog

## Unreleased

### Fixed

- **Designer:** accepts any valid number (alpha 0.001 or 1,234 users a day were refused),
  registers one experiment on a double click, and keeps showing the registered plan when the
  form is edited. Blank names and a negative minimum practical effect are refused.
- **Upload:** a mapping without `user_id` or `variant`, or with one column used twice, is refused
  when it is saved. Messages and mappings of an earlier upload are cleared. The error for a
  broken Parquet file no longer contains the path on the server.
- **Results:** a verdict disappears when the next evaluation fails; the pages of an invalid
  experiment say so; a guardrail without data is "not evaluated" instead of harmless; a 97.5%
  interval is no longer labelled 98%.
- **Empty pages** say what to do next, and a failed request is not shown as "no experiments".
- **Reports:** the PDF cut every line after 110 characters and could not print letters such as
  "ş"; the HTML report was a dump of raw JSON. PDF, HTML and Markdown now show the same tables,
  including the effect, the guardrails and the data checks.
- **Files without data:** a CSV with semicolons or without rows is refused at the upload.
- **Overview** names the arm it describes in an A/B/n test and shows the relative lift of means.
- **Messages** of refused inputs name the field. On a phone the current section stays visible.

### Added

- **History** opens the results of every analysed experiment, not only the latest.
- **Segments** list their p-values with the Holm and Benjamini-Hochberg adjustments.
- **Browser titles** name the page.
- **Settings** come from the running API (`GET /settings`).

## 0.4.0 (2026-12-25)

Corrections to the statistics and to the decision rule. Some experiments that 0.3.0 would have
shipped are now `INCONCLUSIVE` or blocked. Details and measurements are in
[reports/V040_BUG_FIX_REPORT.md](reports/V040_BUG_FIX_REPORT.md).

### Fixed

- **Small samples:** exact test and interval for rates with few conversions; no `SHIP` from
  means with fewer than 30 units per arm.
- **Guardrails** use the score test against the margin, the randomization unit, and the alpha
  of the current look. Missing values are counted per arm.
- **Decision rule fails closed:** a missing or malformed interval, p-value, guardrail or
  expected loss can no longer end in `SHIP`.
- **Interim looks** follow the planned schedule and must extend the earlier data. A concluded
  experiment cannot be decided again with new data (HTTP 409).
- **Clusters:** t distribution, at least 10 clusters per arm, no users without a cluster.
- **Data checks:** missing or invalid parts of a ratio, infinite values, repeated events, users
  missing from the assignment log, users observed too briefly.
- **Causal models** reject covariates that contain the outcome or the assignment, and report
  intervals. The holdout split no longer shares its random stream with the demo data, which had
  left the demo without control users.
- **Skewed metrics with unequal arms** use a permutation test. The t-test gave 14% false
  positives with 1,800 and 200 users, the new test 5%. With a real lift the interval is still
  slightly too short (93.4% coverage).

### Changed

- **Validation:** 10,000 repetitions per scenario, tighter limits, and an end-to-end study of
  the decision rule (`make validate-decisions`).
- **Dependencies:** CI fails on serious advisories; the Docker image installs the exact
  versions of `uv.lock`.
- **Designer:** the times of the interim looks are part of the plan.

### Added

- **Upworthy Research Archive:** adapter, split check over all 4,873 tests, and a report.
- **Online Retail II:** customer-level adapter for A/A tests and simulated lifts on real
  spending, and a report.
- **CLI:** `prepare-upworthy`, `prepare-online-retail`, and `case-study`.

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
