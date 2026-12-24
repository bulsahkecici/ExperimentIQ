# Limitations

## Statistics

- The engine assumes that units were assigned to arms at random and cannot
  detect when they were not. A comparison of self-selected groups can pass every
  check, or only trigger a covariate-imbalance warning, and still be wrong.
- Analytic sample-size formulas and the z/Welch tests use normal approximations;
  rare events and very small samples need exact methods (Fisher's test is available).
- A/B/n analysis compares every treatment arm with control (Holm for p-values,
  Bonferroni for intervals). Arm-versus-arm comparisons and adaptive designs
  (bandits, dropping arms at interim looks) are not supported, and the Bayesian
  summary is computed per arm without a joint posterior over all arms.
- The engine cannot verify when a CUPED covariate was measured. It rejects
  obviously post-treatment names and warns when the covariate is imbalanced
  between arms, but a post-treatment covariate that treatment barely moves can
  pass both checks.
- The direction of improvement (`higher_is_better`) applies to the primary
  metric as a whole; metrics whose desirable direction depends on context need
  a pre-registered choice.
- Interim looks (the `obrien_fleming` stopping rule) cover two-arm, two-sided
  tests of a binary metric with user-level randomization. The Bayesian summary,
  guardrails, segments, and CUPED at an interim look are not adjusted for
  repeated looks, and the planned sample size is not inflated for them (the
  loss of power is small for O'Brien-Fleming boundaries).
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
- Hillstrom has no formal SPDX license on the original release, and no license
  statement was found for Cookie Cats.
