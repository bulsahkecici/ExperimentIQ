# Limitations

## Statistics

- The engine assumes that units were assigned to arms at random and cannot
  detect when they were not. A comparison of self-selected groups can pass every
  check, or only trigger a covariate-imbalance warning, and still be wrong.
- Sample-size formulas use the normal approximation. For rare events the analysis
  switches to exact methods, which need more users than the formula says.
- The exact interval is conservative: it can be clearly wider than necessary.
- For skewed metrics with very unequal arms the permutation test is exact only under "no
  difference at all". When treatment also changes the spread, its error rate is approximate:
  with 1,800 and 200 users and a 20% lift the 95% interval covered 93.4%, below the limit of 94%.
  Arms of similar size avoid the problem. Early interim looks have no valid test for a skewed
  guardrail in this situation, so they cannot `SHIP`.
- CUPED and segment results keep the ordinary t-test in this situation and show a warning.
- A/B/n analysis compares every treatment arm with control (Holm for p-values,
  Bonferroni for intervals). Arm-versus-arm comparisons and adaptive designs
  (bandits, dropping arms at interim looks) are not supported, and the Bayesian
  summary is computed per arm without a joint posterior over all arms.
- The engine knows when a covariate was measured only if the data say so. Otherwise it
  rejects outcomes, the assignment, copies of both, and `post_*` names, and warns when
  the arms differ. A post-treatment covariate that treatment barely moves can pass.
- Causal estimates are exploratory. Their intervals do not include the uncertainty of
  fitting the model.
- The direction of improvement (`higher_is_better`) applies to the primary
  metric as a whole; metrics whose desirable direction depends on context need
  a pre-registered choice.
- Interim looks (the `obrien_fleming` stopping rule) cover two-arm, two-sided
  tests of a binary metric with user-level randomization. The Bayesian summary,
  segments, and CUPED at an interim look are not adjusted for repeated looks, and the
  planned sample size is not inflated for them (the loss of power is small for
  O'Brien-Fleming boundaries).
- Estimates after an early stop are biased away from zero, because a lucky sample stops
  earlier. The interval accounts for the looks; the point estimate is not corrected.
- Data that fail the checks can be corrected and analysed again, although some results
  may have been visible. The audit log records every attempt.
- A pre-registered experiment is concluded by its first valid decision. If a column was
  forgotten in that file, the experiment has to be repeated or read as exploratory.
- Lost users can be detected only if the data contain every assigned user or the plan
  gives the counts of the assignment log (`assigned_counts`). A loss of a few percent in
  one arm can stay below the threshold of the split test.
- Repeated events are recognised by `event_id`, or by rows that are identical in every
  column. A repeated event with a different timestamp and no id is not recognised.
- The decision uses the unadjusted primary test. CUPED is reported next to it but cannot
  turn an `INCONCLUSIVE` into a `SHIP`.
- Always-valid inference (confidence sequences, mSPRT) is not implemented; only
  pre-planned group-sequential looks are supported.
- The PyMC model is an optional extra (installed by `make setup` and in CI) and is checked for convergence and lift recovery on synthetic data only. The EconML path is optional and is not tested.
- Economic outputs are projections that assume full rollout to the stated traffic.
  They are produced only when the analyst supplies `monthly_users` (and a value
  per conversion or unit for money); nothing is assumed.

## Platform

- There is no authentication or authorization. Do not expose the API publicly.
- Background jobs run in the API process with an in-memory registry; state is
  lost on restart and does not scale across workers.
- Analyses run synchronously inside the request; very large uploads are bounded
  by `EXPERIMENTIQ_MAX_UPLOAD_MB` (default 50 MB).
- Browser end-to-end tests are opt-in locally (`make e2e`) because they need a
  Chromium build; CI runs them on every push.
- Docker Compose serves plain HTTP on localhost; TLS and authentication belong
  in a reverse proxy in front of it.

## Data

- ASOS and Criteo are downloadable but have no ingestion adapter.
- Criteo's official download URL returned HTTP 404 on 2026-12-22; the Hugging
  Face mirror is documented separately with its license.
- The Upworthy archive publishes totals per headline, not viewers, so repeated visits
  cannot be detected.
- Online Retail II is sales data without an experiment. It is used only for A/A tests
  and simulated lifts.
- Hillstrom has no formal SPDX license on the original release, and no license
  statement was found for Cookie Cats.
