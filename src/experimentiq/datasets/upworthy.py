"""Upworthy Research Archive: headline A/B tests, 2013 to 2015.

Each row of the archive is one *package* (a headline and an image) with the
number of viewers it was shown to and the number who clicked. Packages with the
same ``clickability_test_id`` were randomized against each other.

- :func:`audit_upworthy` checks the traffic split of every test and compares its
  packages, using the archive's counts directly.
- :func:`prepare_upworthy` expands one test to one row per viewer, the layout the
  pipeline and the upload form expect.

The archive has no control arm. The package created first is used as the
reference; the choice does not look at the results.

In June 2024 the maintainers reported that randomization was unreliable for tests
created between 2013-06-25 and 2014-01-10. The 2020 file read here does not carry
their flag, so the dates are applied instead.

Reference: Matias, Munger, Le Quere, Ebersole, "The Upworthy Research Archive, a
time series of 32,487 experiments in U.S. media", Scientific Data, 2021.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.proportions import two_proportion_ztest_counts
from experimentiq.multiple_testing.corrections import holm
from experimentiq.randomization.srm import sample_ratio_mismatch

EXPECTED_COLUMNS = {
    "created_at",
    "clickability_test_id",
    "headline",
    "eyecatcher_id",
    "impressions",
    "clicks",
}
REPORTED_PROBLEM_START = pd.Timestamp("2013-06-25")
REPORTED_PROBLEM_END = pd.Timestamp("2014-01-11")  # exclusive


def load_packages(raw: pd.DataFrame | str | Path) -> pd.DataFrame:
    """Packages with a ``variant`` label, ordered by test and creation time."""
    frame = pd.read_csv(raw, low_memory=False) if isinstance(raw, str | Path) else raw.copy()
    missing = EXPECTED_COLUMNS - set(frame.columns)
    if missing:
        raise ValidationError(f"Not an Upworthy packages file; missing columns: {sorted(missing)}")
    if (frame["clicks"] > frame["impressions"]).any():
        raise ValidationError("a package has more clicks than viewers")
    frame["created_at"] = pd.to_datetime(frame["created_at"], format="ISO8601")
    frame = frame.sort_values(["clickability_test_id", "created_at"], kind="stable")
    position = frame.groupby("clickability_test_id").cumcount() + 1
    frame["variant"] = "package_" + position.astype(str)
    return frame.reset_index(drop=True)


def _period(started_at: pd.Timestamp) -> str:
    if started_at < REPORTED_PROBLEM_START:
        return "before"
    return "reported_problem" if started_at < REPORTED_PROBLEM_END else "after"


def audit_upworthy(packages: pd.DataFrame, alpha: float = 0.05) -> pd.DataFrame:
    """One row per test: the split check and the Holm-corrected comparisons.

    ``any_difference`` is true when at least one package differs from the
    reference at family-wise level ``alpha``.
    """
    rows: list[dict[str, Any]] = []
    for test_id, test in packages.groupby("clickability_test_id"):
        if len(test) < 2:
            continue
        viewers = [int(n) for n in test["impressions"]]
        clicks = [int(n) for n in test["clicks"]]
        split = sample_ratio_mismatch(viewers, [1 / len(viewers)] * len(viewers))
        results = [
            two_proportion_ztest_counts(clicks[0], viewers[0], clicks[i], viewers[i])
            for i in range(1, len(viewers))
        ]
        family = holm([1.0 if r.p_value is None else r.p_value for r in results], alpha=alpha)
        started_at = test["created_at"].min()
        rows.append(
            {
                "test_id": str(test_id),
                "started_at": started_at,
                "period": _period(started_at),
                "packages": len(viewers),
                "viewers": sum(viewers),
                "click_rate": sum(clicks) / sum(viewers),
                "same_image": test["eyecatcher_id"].nunique(dropna=False) == 1,
                "distinct_headlines": test["headline"].is_unique,
                "srm_p_value": float(split["p_value"]),
                "srm_detected": bool(split["srm_detected"]),
                "any_difference": any(r["reject"] for r in family["results"]),
            }
        )
    return pd.DataFrame(rows)


def identical_pairs(packages: pd.DataFrame, alpha: float = 0.05) -> dict[str, Any]:
    """Compare packages of one test that show the same headline and image.

    If nothing else differed, about ``alpha`` of these pairs would be
    significant. The first two packages of every such group are used, and tests
    from the reported problem period are left out.
    """
    p_values = []
    keys = ["clickability_test_id", "headline", "eyecatcher_id"]
    started = packages.groupby("clickability_test_id")["created_at"].transform("min")
    usable = packages.loc[[_period(s) != "reported_problem" for s in started]]
    for _, group in usable.groupby(keys):
        if len(group) < 2:
            continue
        a, b = group.iloc[0], group.iloc[1]
        result = two_proportion_ztest_counts(
            int(a["clicks"]), int(a["impressions"]), int(b["clicks"]), int(b["impressions"])
        )
        p_values.append(1.0 if result.p_value is None else result.p_value)
    rate = float(np.mean(np.array(p_values) < alpha)) if p_values else None
    return {"pairs": len(p_values), "alpha": alpha, "share_significant": rate}


def prepare_upworthy(packages: pd.DataFrame, test_id: str) -> pd.DataFrame:
    """One row per viewer of ``test_id`` with a 0/1 ``clicked`` column.

    The archive publishes totals only, so ``user_id`` is a running number and the
    file cannot show whether a person was counted twice.
    """
    test = packages.loc[packages["clickability_test_id"] == test_id]
    if len(test) < 2:
        raise ValidationError(f"test '{test_id}' is not in the file or has a single package")
    parts = [
        pd.DataFrame(
            {
                "variant": row["variant"],
                "clicked": np.repeat(
                    [1, 0], [int(row["clicks"]), int(row["impressions"]) - int(row["clicks"])]
                ),
            }
        )
        for _, row in test.iterrows()
    ]
    out = pd.concat(parts, ignore_index=True)
    out.insert(0, "user_id", [f"v{i:06d}" for i in range(len(out))])
    out.insert(0, "experiment_id", f"upworthy_{test_id}")
    return out
