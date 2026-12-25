# Version 0.4.0: final audit

2026-12-25. This page collects the results of the other reports and gives the release decision.

## Decision: CONDITIONAL_GO

All four P0 bugs are fixed and tested, so nothing blocks the release. It is conditional because
one validation scenario fails, two are unclear, and two dependency advisories have no fixed
release yet. The conditions are listed below.

## Bugs

| ID | Severity | Problem | Before | After | Status |
| --- | --- | --- | --- | --- | --- |
| BUG-001 | P0 | `SHIP` from four users | `SHIP` | `INCONCLUSIVE`, exact test | PASS |
| BUG-002 | P0 | Lower-is-better binary guardrail | NaN | correct p-value and interval | PASS |
| BUG-003 | P0 | Missing confidence interval | `SHIP` | `INCONCLUSIVE` | PASS |
| BUG-004 | P0 | Missing Bayesian expected loss | `SHIP` | `INCONCLUSIVE` | PASS |
| BUG-005 | P1 | Guardrail without a result | `SHIP` | `INCONCLUSIVE` | PASS |
| BUG-006 | P1 | Interim looks can be replaced | accepted | rejected, HTTP 409 after the end | PASS |
| BUG-007 | P1 | Guardrails ignore clusters | 20% wrongly passed | 5.2% (nominal 5%) | PASS |
| BUG-008 | P1 | Unusable data reach the decision | `SHIP` | `INVALID_EXPERIMENT` | PARTIAL |
| BUG-009 | P1 | Leakage in causal models | accepted | rejected | PARTIAL |
| BUG-010 | P1 | Validation limits too loose | Type I error ≤ 8% | ≤ 6%, whole interval | PASS |
| BUG-011 | High | Vulnerable dependency hidden by CI | CI green | CI blocks, 2 dated exceptions | PARTIAL |
| BUG-012 | P1, new | Skewed metrics with unequal arms | 14.2% Type I error | 5.0%, coverage 93.4% under a lift | PARTIAL |
| BUG-013 | P2, new | Holdout split of the causal demo | one arm only | both arms | PASS |

Why four of them are `PARTIAL`:

- **BUG-008:** Users who were assigned but are not in the file are found only if the counts of the
  assignment log are given, or if so many are missing that the split check fails.
- **BUG-009:** A column measured after the assignment is not recognised if it has another name, no
  measurement time, and hardly reacts to treatment.
- **BUG-011:** The gate works, but the Pillow advisory itself is still open.
- **BUG-012:** The interval is slightly too short when treatment really changes a skewed metric in
  a small arm.

## Checks

| Area | Result | Report |
| --- | --- | --- |
| Python tests | 567 passed, coverage 97% (unchanged) | `V040_REGRESSION_TEST_REPORT.md` |
| Frontend and browser tests | 19 and 8 passed | the same |
| Docker Compose with PostgreSQL | builds, migrates, and runs the demo | the same |
| Existing tests | none changed or removed | the same |
| Methods, 10,000 repetitions | all 9 checks pass | `SCIENTIFIC_VALIDATION_REPORT.md` |
| Whole decision, 26 scenarios | 23 pass, 2 unclear, **1 fails** | `V040_SCIENTIFIC_VALIDATION.md` |
| npm audit | 0 advisories | `V040_SECURITY_REPORT.md` |
| Python audit | **2 advisories open**, 0 blocking | the same |

The acceptance limits were committed before the first run and not changed afterwards.

## Conditions

1. **Pillow and LightGBM:** update when fixed versions appear, at the latest by 2027-02-28. After
   that date CI fails. Until then the `causal` extra should not be used with model files from
   others.
2. **Skewed metrics:** use arms of similar size. With 1,800 and 200 users the interval can
   understate a real gain. The false `SHIP` rate stays inside its limit.
3. **Clusters:** plan more than 10 per arm. At exactly 10 it is not shown that the false `SHIP`
   rate is below 3%.
4. **Sample size:** do not use the 10% tolerance to extend an experiment on purpose.
5. **Assigned users:** give `assigned_counts` in the plan whenever an assignment log exists.
6. **Access:** the API has no login. Do not open it to a public network.

## Not verified

- The EconML path and causal estimates on real data
- The CI workflow on GitHub with these changes, because nothing has been pushed yet
- System packages in the Docker base images
- Designs outside the simulated scenarios
