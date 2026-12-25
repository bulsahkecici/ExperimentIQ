# Datasets

Links and licenses were last checked on 2026-12-22 (Cookie Cats: 2026-12-24;
Upworthy and Online Retail II: 2026-12-25).

## Support status

| Dataset | Downloaded by `scripts/download_datasets.py` | Usable in the upload → analysis pipeline |
| --- | --- | --- |
| Hillstrom MineThatData | yes | **yes**, via `experimentiq prepare-hillstrom` |
| Cookie Cats | yes | **yes**, directly: map `version` to `variant` |
| Upworthy Research Archive | yes | **yes**, one test at a time via `experimentiq prepare-upworthy` |
| Online Retail II | yes | only as A/A or simulated-lift data via `experimentiq prepare-online-retail`; it is not an experiment |
| ASOS Digital Experiments | yes | no: experiment-level daily summaries, not unit-level rows |
| Criteo Uplift v2.1 | yes (Hugging Face mirror) | no adapter: ~14M rows exceed the upload limit; use the engine's causal functions directly in Python |
| Synthetic generator | n/a | yes (demo and validation) |

### Hillstrom end to end

```bash
.venv/bin/python scripts/download_datasets.py hillstrom
.venv/bin/experimentiq prepare-hillstrom --arm womens   # writes data/processed/hillstrom_womens_vs_none.csv
```

Upload the processed CSV to an experiment; the suggested column mapping is
complete. Result (women's e-mail vs. no e-mail, 21,387 vs.
21,306 customers, SRM p = 0.70):

| Metric | Absolute lift | 95% CI |
| --- | --- | --- |
| Conversion | +0.31 pp | [+0.15, +0.47] pp |
| Visit | +4.52 pp | [+3.89, +5.16] pp |
| Spend per customer | +$0.42 | [+$0.17, +$0.68] |

Because the analysis was not pre-registered in ExperimentIQ, the decision engine
labels it exploratory (`INCONCLUSIVE` with `NOT_PREREGISTERED`). `history` is
used as the CUPED covariate; it explains little outcome variance here (variance
reduction < 1%).

For the three-arm test, prepare the file with `--arm all`, list `mens` and `womens`
as treatment arms, and use `visit` as the primary metric. SRM p = 0.90.

| Site visit vs. no e-mail | Absolute lift | 97.5% simultaneous CI | Holm p |
| --- | --- | --- | --- |
| Men's e-mail | +7.66 pp | [+6.90, +8.42] pp | 1.1e-111 |
| Women's e-mail | +4.52 pp | [+3.80, +5.25] pp | 3.2e-44 |

### Cookie Cats end to end

```bash
.venv/bin/python scripts/download_datasets.py cookie_cats   # writes data/raw/cookie_cats.csv
```

In the designer set the primary metric to `retention_7`, the control label to
`gate_30`, and the treatment label to `gate_40`. After the upload, map `version`
to `variant` (`userid` is matched automatically). Result: day-7 retention
-0.82 pp, 95% CI [-1.33, -0.31] pp, p = 0.0016, `DO_NOT_SHIP`. SRM p = 0.009.

### Upworthy end to end

```bash
.venv/bin/python scripts/download_datasets.py upworthy
.venv/bin/experimentiq prepare-upworthy --test-id 54335ae5d2cea786b800000a
```

This writes one row per viewer to `data/processed/`. In the designer set the primary
metric to `clicked`, the control label to `package_1`, and list `package_2` to
`package_9` as treatment arms. Result: `INCONCLUSIVE`, smallest Holm p = 0.096.

`experimentiq case-study upworthy` checks all 4,873 tests; see the
[Upworthy report](../reports/UPWORTHY_REPORT.md).

### Online Retail II end to end

Reading the workbook needs the `datasets` extra, which `make setup` installs.

```bash
.venv/bin/python scripts/download_datasets.py online_retail
.venv/bin/experimentiq prepare-online-retail --seed 42              # A/A test
.venv/bin/experimentiq prepare-online-retail --seed 42 --lift 0.2   # simulated +20%
```

Both write `data/processed/online_retail_split.csv`, with `revenue` as the primary metric
and `pre_experiment_revenue` as the CUPED covariate. The variants are drawn at random by
this command; do not present the result as an effect measured at the retailer. See the
[Online Retail II report](../reports/ONLINE_RETAIL_REPORT.md).

### Your own data

- One row per user or per event, with a unit ID, a variant column, and an outcome.
- Variant values can be text or codes; the labels in the plan must match them
  (`0` and `1` for a 0/1 column).
- Metrics must be numeric. Code a yes/no outcome as 1/0 and remove currency signs.
- Enter the planned allocation if it is not an equal split. Otherwise the SRM
  check blocks the analysis.
- The arms must have been assigned at random. See [LIMITATIONS.md](LIMITATIONS.md).

## 1. Criteo Uplift Prediction Dataset (v2.1)

- **Source:** Criteo AI Lab, https://ailab.criteo.com/criteo-uplift-prediction-dataset/
- **Paper:** Diemert et al., AdKDD 2018; Diemert, Betlei, Renaudin, Amini, "A Large Scale Benchmark for Individual Treatment Effect Prediction and Uplift Modeling", NeurIPS 2021 Datasets and Benchmarks.
- **Official download checked 2026-12-22:** `http://go.criteo.net/criteo-research-uplift-v2.1.csv.gz` returned HTTP 404.
- **Mirror:** Hugging Face `criteo/criteo-uplift`, file `criteo-research-uplift-v2.1.csv.gz` (~311 MB compressed, 13,979,592 rows).
- **License:** Hugging Face card lists CC BY-NC-SA 4.0. The NeurIPS 2021 paper page lists CC BY-NC-ND 4.0. Confirm the license on the source you download from before redistribution. This repository does not vendor the raw file.
- **Size:** ~14 million rows.
- **Features:** `f0`–`f11` anonymized features; `treatment`; `visit`; `conversion`; `exposure`.
- **Treatment:** 1 = advertising treatment, 0 = control. Global treatment ratio ≈ 0.85.
- **Outcomes:** visit and conversion.
- **Randomization:** assembled incrementality tests. Privacy-preserving subsampling means the original incrementality cannot be recovered.
- **Bias / limitations:** anonymized features, treatment imbalance, very low conversion rate, exposure is post-treatment.
- **Possible analyses (no adapter in this release):** ATE, uplift / CATE, Qini, and policy value with the engine's causal functions in Python. Not a substitute for a clean 50/50 product A/B test.

## 2. Kevin Hillstrom MineThatData email dataset

- **Source:** Kevin Hillstrom, MineThatData E-Mail Analytics challenge, 20 March 2008.
- **Download:** http://www.minethatdata.com/Kevin_Hillstrom_MineThatData_E-MailAnalytics_DataMiningChallenge_2008.03.20.csv
- **Checked 2026-12-22:** HTTP 200, 3,964,977 bytes.
- **License:** The original post released the file publicly for the challenge and did not attach an SPDX license. Attribute Hillstrom / MineThatData. Do not treat third-party Kaggle license tags as the original license.
- **Size:** 64,000 customers.
- **Features:** recency, history, merchandise flags, zip code, newbie, channel.
- **Treatment:** Mens E-Mail, Womens E-Mail, No E-Mail; described as random thirds.
- **Outcomes:** visit, conversion, spend over two weeks.
- **Randomization:** three-arm randomized email test as described by the publisher.
- **Limitations:** one retailer, two-week window, no formal license text.
- **Supported analyses:** two-arm comparisons (`--arm womens` or `--arm mens`) and the full three-arm A/B/n experiment (`--arm all`, Holm-corrected) for conversion, visit, and spend; CUPED using `history`.

## 3. ASOS Digital Experiments Dataset

- **Source:** Liu, Cardoso, Couturier, McCoy, OSF, DOI 10.17605/OSF.IO/64JSB.
- **Download:** https://osf.io/62t7f/download (`asos_digital_experiments_dataset.parquet`).
- **Checked 2026-12-22:** reachable, 1,003,239 bytes, SHA-256 `bdf88b27185d3f7e65912cbb421129a32ae347c2fb0d9442fe54d74266551524`.
- **License:** CC BY 4.0.
- **Size:** 78 experiments, daily cumulative summaries.
- **Schema:** experiment_id, variant_id, metric_id, time_since_start, count/mean/variance for control and treatment.
- **Treatment:** anonymized variant identifiers; control summaries are stored on the treatment rows.
- **Randomization:** online controlled experiments at ASOS, anonymized.
- **Limitations:** no user-level rows; results do not represent ASOS business performance.
- **Possible analyses (no adapter in this release):** daily looks could be fed to the sequential endpoint by hand; the platform does not ingest the file directly.

## 4. Cookie Cats

- **Source:** A/B test in the mobile game Cookie Cats (Tactile Entertainment), distributed through a DataCamp project and Kaggle.
- **Download:** a public GitHub copy, https://github.com/ryanschaub/Mobile-Games-A-B-Testing-with-Cookie-Cats (`cookie_cats.csv`).
- **Checked 2026-12-24:** HTTP 200, 2,707,297 bytes, SHA-256 `5ab54d761fbddcd50de7b88e4eaf7837cba4569474f50c043a4d17ee342c46bd`.
- **License:** no license statement was found. The file is not included in this repository; check the terms before redistributing it.
- **Size:** 90,189 players.
- **Features:** none measured before assignment, so CUPED and segments are not available.
- **Treatment:** `version`: first gate at level 30 (`gate_30`, control) or level 40 (`gate_40`).
- **Outcomes:** `retention_1`, `retention_7`, `sum_gamerounds` (rounds in the first week).
- **Randomization:** at install, as described by the publisher.
- **Limitations:** the split is slightly uneven (SRM p = 0.009), and one player has 49,854 rounds, which inflates the variance of the mean.
- **Supported analyses:** two-arm comparison of all three outcomes.

## 5. Upworthy Research Archive (exploratory packages)

- **Source:** Matias, Munger, Le Quere, Ebersole, Scientific Data, 2021. https://osf.io/jd64p/
- **Download:** https://osf.io/download/3vqmp/ (`upworthy-archive-exploratory-packages-03.12.2020.csv`).
- **Checked 2026-12-25:** 14,260,949 bytes, SHA-256 `8368313b060f4015a0c6fb34e6d788163cee29554144aba9390b14922eb9d8ce`, equal to the hash published by OSF.
- **License:** CC BY 4.0.
- **Size:** 22,666 packages in 4,873 tests, January 2013 to April 2015.
- **Schema:** one row per package with test ID, headline, image ID, viewers (`impressions`), and `clicks`.
- **Treatment:** the package. There is no control; the package created first is used as the reference.
- **Randomization:** viewers were assigned to packages at random. The maintainers advise against using tests created from 2013-06-25 to 2014-01-10, where the assignment was faulty.
- **Limitations:** totals only, no viewer-level rows, and packages that look identical differ more often than chance allows.
- **Supported analyses:** split check and Holm-corrected comparisons for every test; the full pipeline for one test.

## 6. Online Retail II

- **Source:** Chen, D. (2012), UCI Machine Learning Repository, DOI 10.24432/C5CG6D.
- **Download:** https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip
- **Checked 2026-12-25:** 45,622,418 bytes, SHA-256 `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb`.
- **License:** CC BY 4.0.
- **Size:** 1,067,371 invoice lines, 2009-12-01 to 2011-12-09, in two sheets. The sheets share 22,523 lines (2010-12-01 to 2010-12-09), which are counted once.
- **Treatment:** none. The adapter assigns customers at random.
- **Outcomes:** net revenue per customer and whether the customer ordered, December 2010 to February 2011.
- **Limitations:** observational sales data from one wholesaler; 23% of lines have no customer ID.
- **Supported analyses:** A/A tests, tests with a simulated lift, and CUPED with real pre-period spend.

## 7. Synthetic generator

- **Source:** `experimentiq.simulation.generator`
- **License:** MIT (this repository)
- **Purpose:** ground-truth Type I error, power, coverage, CUPED, SRM, HTE, peeking.

## Download policy

`scripts/download_datasets.py` attempts the reachable URLs above and logs each
result, including failures, to `reports/dataset_download_log.json`.
Raw and processed files stay out of git.
