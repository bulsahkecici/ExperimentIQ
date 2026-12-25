# Version 0.4.0: regression tests

Run on 2026-12-25, Python 3.12.14, macOS on arm64. Docker checks ran in Linux containers.

## All checks

| Check | 0.3.0 (CI) | 0.4.0 |
| --- | --- | --- |
| Python tests | 289 passed, 1 skipped | 567 passed, 1 skipped |
| Python coverage | 97% | 97% |
| Frontend tests (Vitest) | 17 passed | 19 passed |
| Browser tests (Playwright) | 8 passed | 8 passed |
| Ruff, Ruff format, mypy | pass | pass |
| ESLint, TypeScript | pass | pass |
| Docker Compose: PostgreSQL, migrations, API, nginx UI | pass | pass, the demo ends in `SHIP` |
| API tests on PostgreSQL 16 instead of SQLite | not run | 70 passed |
| Python dependency audit | exit code 1, ignored | exit code 0, 2 dated exceptions |
| npm audit | 0 | 0 |

The skipped entry is the browser suite, which needs its own switch. It ran separately (row 4).
The PostgreSQL run used a copy of the tests with another database address; it is not part of CI.

Coverage says which lines ran, not whether the statistics are right. BUG-001 to BUG-012 were all
present at 97% coverage. The error rates are in `V040_SCIENTIFIC_VALIDATION.md`.

## Existing tests

No existing test was changed, removed or relaxed: the only differences in the test folders since
0.3.0 are new files. The published results for Upworthy and Online Retail II were calculated again
and are identical.

## New tests on the old code

Each new file was also run against version 0.3.0. The last row was run against the commit before
its fix (`55705f6`), because it uses functions that 0.3.0 does not have.

| File | Bugs | Old code | 0.4.0 |
| --- | --- | --- | --- |
| `tests/test_small_sample_inference.py` | 001 | 21 failed, 2 passed | 23 passed |
| `tests/test_guardrail_inference.py` | 002 | 22 failed, 3 passed | 25 passed |
| `tests/test_decision_fail_closed.py` | 003, 004, 005 | 45 failed, 4 passed | 49 passed |
| `tests/test_clusters_and_data_validity.py` | 006, 007, 008 | 22 failed, 3 passed | 25 passed |
| `backend/tests/test_api_sequential_integrity.py` | 006 | 23 failed, 3 passed | 26 passed |
| `tests/test_causal_leakage.py` | 009, 013 | 45 failed, 2 passed | 47 passed |
| `tests/test_simulation_criteria.py` | 010 | cannot be imported | 42 passed |
| `tests/test_dependency_audit.py` | 011 | cannot be imported | 8 passed |
| `tests/test_skewed_metrics.py` | 012 | 13 failed | 13 passed |

How to read this:

- The tests that pass on the old code guard behaviour that was right and had to stay.
- Two files test modules that did not exist, so they cannot fail in a meaningful way on old code.
- Some failures come from a parameter that the old function did not have, not from a wrong
  number. The wrong numbers themselves are in the "Before" columns of `V040_BUG_FIX_REPORT.md`,
  which come from a script that ran unchanged on both versions.

## Compatibility with saved experiments

A copy of a 0.3.0 database with 23 experiments was opened with the new code. All 7
pre-registrations still match their hash, and the 10 experiments that were analysed again kept
their label.

Plans registered with 0.3.0 have no look schedule. They still work and carry a warning.
