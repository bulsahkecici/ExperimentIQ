# Experiment design

1. Choose the primary metric and whether higher or lower values are better
   (conversion versus churn, for example), then the baseline (for a continuous or
   revenue metric also the standard deviation per user), MDE, alpha, power,
   and the planned allocation. The MDE is the size of the improvement; for a
   lower-is-better metric it is a reduction. The designer computes the sample
   size and the duration from daily traffic, rounded up to full weeks.
2. Set the **minimum practical effect** (MPE): the smallest lift worth shipping.
   `SHIP` requires the confidence interval's lower bound to exceed it, so the
   sample size should be planned for the effect *above* the MPE. Example: with a
   10% baseline, an expected +2.5 pp lift and an MPE of 1 pp, plan for
   +1.5 pp (13,380 users at 80% power); this is what the demo does.
3. Register guardrails as non-inferiority margins on unit-level metrics, and
   the test (two-sided by default; one-sided only in the direction of
   improvement). Optionally give monthly traffic and a value per conversion
   for business projections; without them no projection is made.
   Choose the stopping rule here too: one analysis at the planned sample size, or
   interim looks with O'Brien-Fleming boundaries. With interim looks, choose how many;
   their times are frozen with the plan. Upload the cumulative data and run the
   analysis at each look.
4. Pre-register. The plan is frozen and hashed; it must happen before any data
   are uploaded, and it can happen only once.
5. Upload data, including every assigned user (0 for those who did nothing). Leaving
   out users without activity removes the comparison that randomization made fair.
   Review the quality checks, then analyse (the **Run analysis**
   button on the Data Quality page). Every action is written
   to the audit log, and every report records the data's SHA-256.

For an A/B/n test, list the treatment arms (comma separated in the designer;
like the control label, they must match the variant values in the data). Traffic is split equally, the
sample size splits alpha across the treatment-versus-control comparisons
(Bonferroni), and the analysis compares every arm with control with a Holm
correction. The decision names the arm to ship, if any, and shows each arm's
own decision.
