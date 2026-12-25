# Causal inference

Randomized assignment identifies the ATE under standard SUTVA assumptions.
CATE models estimate conditional averages. A single user's realized treatment
effect is not observed.

Observational use of the same learners additionally requires unconfoundedness
and overlap. ExperimentIQ labels exploratory segments as exploratory.

## Features

Features have to be measured before treatment. Rejected are the outcome, the treatment,
columns that repeat either of them, the outcome columns of the standard schema, names that
start with `post_`, and duplicates. If the data contain measurement times, pass
`measured_at` and `assigned_at`; a feature measured after assignment is then rejected and
the result says `timing: verified`. Without them it says `not verified`. A feature that
differs between the arms more than chance allows is reported.

## Assignment probability and overlap

In an experiment the assignment probability is known. The pipeline takes it from the
planned allocation, and `propensity` sets it for direct calls. If it is not given it is
estimated, clipped to 0.05 to 0.95, and the share of units outside that range is reported.

## Evaluation

Uplift, Qini, AUUC, calibration and policy value use a holdout with the same share of both
arms as the data. Differences come with standard errors and 95% intervals. A group that
contains only one arm has no effect estimate: the value is `null`, not zero.

Every result is marked `exploratory` and none enters the decision.
