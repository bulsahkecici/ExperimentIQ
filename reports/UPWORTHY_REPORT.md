# Upworthy headline tests

Run on 2026-12-25 on the exploratory file of the Upworthy Research Archive: 4,873
A/B tests, 22,666 headline and image packages, 81.0 million viewers, 1.23 million
clicks. All figures are in `reports/upworthy.json`. To reproduce them:

```bash
.venv/bin/python scripts/download_datasets.py upworthy
.venv/bin/experimentiq case-study upworthy
```

## 1. The split check finds the broken months

Every test should have sent the same number of viewers to each package. The engine's
sample ratio check (chi-square, threshold 0.001) was run on all of them.

| Tests created | Tests | Split check failed | Share |
| --- | --- | --- | --- |
| 2013-01-26 to 2013-06-24 | 343 | 10 | 2.9% |
| 2013-06-25 to 2014-01-10 | 1,050 | 735 | 70.0% |
| 2014-01-11 to 2015-04-29 | 3,480 | 8 | 0.2% |

With a working split, about 0.1% would fail by chance. The middle row is the period
for which the archive's maintainers reported a randomization fault in June 2024. The
check only sees the viewer counts, and it points at the same months:

| Month | Failed | Month | Failed |
| --- | --- | --- | --- |
| May 2013 | 1 of 81 | Oct 2013 | 115 of 152 |
| Jun 2013 | 33 of 148 | Nov 2013 | 120 of 142 |
| Jul 2013 | 104 of 176 | Dec 2013 | 127 of 147 |
| Aug 2013 | 107 of 178 | Jan 2014 | 16 of 146 |
| Sep 2013 | 118 of 179 | Feb 2014 | 1 of 168 |

The 30% of tests in that period that pass are not proven sound. A fault can leave the
counts even, so the whole period is left out below. The first five months of 2013 are
also above 0.1%, and I would not rely on them either.

## 2. Why the check has to come first

This is the largest test in the faulty period (`527190b9ef5ec6b640002994`):

| Package | Headline | Viewers | Click rate | Holm p vs. package 1 |
| --- | --- | --- | --- | --- |
| 1 | If You Are Wondering What Costumes NOT To Wear... | 13,758 | 1.28% | |
| 2 | Before You Or Your Kids Throw On That... | 14,901 | 1.18% | 0.45 |
| 3 | same headline as 1, other image | 12,411 | 1.65% | 0.034 |
| 4 | same headline as 2, other image | 12,893 | 1.65% | 0.034 |
| 5 | same headline as 1, third image | 13,589 | 2.55% | 6e-14 |

On click rates alone, package 5 doubles the original. The engine answers
`INVALID_EXPERIMENT`: with an even split, 14,901 viewers against 12,411 does not
happen by chance. Package 5 may still be the better one, but this test cannot show it.

## 3. How often does a headline matter?

The remaining 3,472 tests were created from 2014-01-11 on and pass the split check. The
median test has 15,372 viewers and a 1.14% click rate. The archive has no control, so
the package created first is the reference, and p-values are Holm-corrected within
each test.

| Tests | n | At least one package differs from the first |
| --- | --- | --- |
| All | 3,472 | 34.8% |
| Same image, only the headline changes | 1,510 | 43.0% |

So in more than half of the tests, no package could be told apart from the first one.
An example is the largest headline-only test (`54335ae5d2cea786b800000a`, nine headlines,
76,900 viewers). Click rates run from 0.48% to 0.99%, the smallest corrected p-value is
0.096, and the decision is `INCONCLUSIVE`.

## 4. A result that lowers confidence in section 3

Some tests contain two packages with the same headline and the same image. If nothing
else differed, 5% of such pairs would be significant at 0.05. Of 878 pairs outside the
faulty period, 12.8% are.

I do not know why. Almost all pairs differ in some other recorded field, such as the
summary or the link; to the authors' knowledge, those were not shown in the test. Another
explanation is that viewers are not fully independent, for example when one person is counted more
than once. In that case the standard errors are too small, and the shares in section 3
are too high. Viewer-level data would settle it, but only totals were published.

## Limits

- Plans were not registered, so nothing here can be more than exploratory.
- Clicks are the only outcome. A headline that wins clicks may lose readers.
- This is the archive's exploratory sample. Its authors keep a larger confirmatory
  file for hypotheses fixed in advance, and it was not opened.

## Source

Matias, J. N., Munger, K., Le Quere, M. A., Ebersole, C. (2021). The Upworthy Research
Archive, a time series of 32,487 experiments in U.S. media. *Scientific Data*.
Data: https://osf.io/jd64p/, CC BY 4.0. The faulty period is described at
https://upworthy.natematias.com/about-the-archive.
