# Design FAQ

Short answers to the questions that shaped the statistical design.

## Why is a user-randomized experiment analyzed at user level?

Event rows from the same user are dependent. Treating them as independent understates variance and inflates Type I error.

## Why is SRM tested at a stricter alpha than 0.05?

Large samples make tiny allocation deviations statistically detectable. Operational SRM checks often use 0.001 so that only material mismatches block a decision.

## Why is Mann-Whitney not a median test?

The Mann-Whitney null is stochastic equality / exchangeability. A median interpretation needs extra shape assumptions.

## Why does peeking inflate false positives?

A fixed-horizon p-value is calibrated for one look. Repeated looks create many chances to cross 0.05 under the null.

## What does CUPED assume?

The covariate is pre-treatment (or otherwise unaffected by assignment) and correlated with the outcome. Theta estimated on the same data used for evaluation can overfit; cross-fitting or historical data is safer.

## Why is p < 0.05 not a ship rule?

A tiny effect can be statistically detectable and commercially irrelevant. Guardrails, validity, and practical significance also matter.

## How do FWER and FDR differ?

FWER is the probability of any false rejection. FDR is the expected share of false discoveries among rejected hypotheses.

## Why can't we observe an individual treatment effect?

Each unit is seen under one treatment. CATE is a conditional average, not the realized individual contrast.

## Why keep frequentist and Bayesian results separate?

They answer different questions. Combining them after seeing the data can inflate error rates.

## What should be checked before trusting a dashboard lift?

Assignment integrity, SRM, unit of analysis, pre-registration, observation window, metric definition, and whether the interval excludes the practical null.
