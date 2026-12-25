# Online Retail II: the engine on real spending

Online Retail II is a sales ledger, not an experiment. Nobody was assigned to a
variant, so it cannot say whether any change worked. This report uses its customers to
test the engine: they are split at random, and the engine is asked what it sees.

Run on 2026-12-25 with seed 42. All figures are in `reports/online_retail.json`. To
reproduce them:

```bash
.venv/bin/python scripts/download_datasets.py online_retail
.venv/bin/experimentiq case-study online-retail   # about 30 seconds
```

## The customers

The 4,268 customers who ordered between 2009-12-01 and 2010-11-30. The outcome is their
net spend from 2010-12-01 to 2011-02-28, with cancellations subtracted.

| | |
| --- | --- |
| Ordered in those three months | 33.1% |
| Mean spend | £312 |
| Median spend | £0 |
| Standard deviation | £1,545 |
| Largest customer | £57,821 |
| Share of spend from the top 1% of customers | 35% |
| Correlation with spend in the year before | 0.85 |

This is a hard case for a t-test. The averages depend on a few wholesalers, and the
synthetic data in the [validation report](SCIENTIFIC_VALIDATION_REPORT.md) is far tamer.

## 1. No effect: does the engine stay quiet?

The customers were split 50/50 at random 5,000 times, and nothing else was changed. Any
significant result is a false positive.

| Method | False positives (target 5%) | 95% intervals that contain 0 |
| --- | --- | --- |
| Welch t-test | 4.6% ± 0.3 | 95.4% ± 0.3 |
| Welch with CUPED | 4.4% ± 0.3 | 95.6% ± 0.3 |

± is the Monte Carlo standard error, in percentage points. Both methods hold their error
rate on this data, slightly on the safe side.

## 2. A simulated 20% lift: does the engine see it?

The same 5,000 splits, with the spend of every treated customer multiplied by 1.2. The
true effect is therefore known: £62.46 per customer. **The lift is simulated.** It is not
something the retailer did.

| Method | Mean estimate | Effect detected | 95% intervals that contain £62.46 | Median interval width |
| --- | --- | --- | --- | --- |
| Welch t-test | £62.58 | 21.3% ± 0.6 | 95.4% ± 0.3 | £205 |
| Welch with CUPED | £62.75 | 61.5% ± 0.7 | 95.6% ± 0.3 | £110 |

- Neither method is biased, but the plain test misses a 20% lift in revenue four times
  out of five. With 4,268 customers and spending this uneven, the sample is too small.
- CUPED uses last year's spend to remove 71% of the variance and finds the lift almost
  three times as often, with the same customers.

## What this means for the product

The decision rule uses the plain test; CUPED is reported next to it. On data like this,
that leaves a lot of power unused. In one of these splits (`--seed 42 --lift 0.2`) the
plain test gives p = 0.21 and CUPED gives p = 0.0008, and the decision is
`INCONCLUSIVE`. Letting a plan name CUPED as its primary analysis is on the
[roadmap](../ROADMAP.md).

## Limits

- The results describe these customers and this quarter. Another shop will have another
  distribution.
- Both sections use the same 5,000 splits, so they are not independent evidence.
- A lift that multiplies everyone's spend by the same factor is simpler than a real one.
- 23% of the invoice lines have no customer ID and are left out.

## Source

Chen, D. (2012). Online Retail II. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D, CC BY 4.0.
