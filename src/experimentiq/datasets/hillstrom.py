"""Kevin Hillstrom MineThatData e-mail experiment (2008).

The publisher describes a three-arm randomized test (no e-mail, men's e-mail,
women's e-mail, roughly one third each) with two-week outcomes. This adapter
produces a two-arm comparison (``treatment_arm="womens"`` or ``"mens"``) or the
full three-arm A/B/n experiment (``treatment_arm="all"``: variants ``control``,
``womens``, ``mens``) in the canonical ExperimentIQ schema.

Mapping:

- ``segment`` -> ``variant`` ("No E-Mail" is control)
- ``conversion`` -> ``converted``, ``spend`` -> ``revenue``, ``visit`` kept
- ``history`` (prior-year spend) -> ``pre_experiment_revenue`` (pre-treatment,
  valid as a CUPED covariate)
- ``history_segment`` -> ``customer_segment``
- ``recency``, ``newbie``, ``channel``, ``zip_code``, ``mens``, ``womens``
  are kept under their original names; none is relabelled as a different
  concept.

The file has no user identifier or timestamps; the row number becomes
``user_id`` and timestamp-based checks are skipped.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experimentiq.exceptions import ValidationError

ARMS = {"womens": "Womens E-Mail", "mens": "Mens E-Mail"}
CONTROL_ARM = "No E-Mail"
EXPECTED_COLUMNS = {
    "recency",
    "history_segment",
    "history",
    "mens",
    "womens",
    "zip_code",
    "newbie",
    "channel",
    "segment",
    "visit",
    "conversion",
    "spend",
}


def prepare_hillstrom(
    raw: pd.DataFrame | str | Path, treatment_arm: str = "womens"
) -> pd.DataFrame:
    """Return a canonical frame with control = no e-mail.

    ``treatment_arm`` is ``"womens"`` or ``"mens"`` for a two-arm comparison, or
    ``"all"`` for the three-arm experiment.
    """
    if treatment_arm not in {*ARMS, "all"}:
        raise ValidationError(f"treatment_arm must be one of {sorted({*ARMS, 'all'})}")
    frame = pd.read_csv(raw) if isinstance(raw, str | Path) else raw.copy()
    missing = EXPECTED_COLUMNS - set(frame.columns)
    if missing:
        raise ValidationError(f"Not a Hillstrom file; missing columns: {sorted(missing)}")
    frame = frame.reset_index(drop=True)
    frame["user_id"] = [f"h{i:06d}" for i in range(len(frame))]
    if treatment_arm == "all":
        out = frame.loc[frame["segment"].isin([CONTROL_ARM, *ARMS.values()])].copy()
        labels = {CONTROL_ARM: "control", **{name: arm for arm, name in ARMS.items()}}
        out["variant"] = out["segment"].map(labels)
    else:
        out = frame.loc[frame["segment"].isin([CONTROL_ARM, ARMS[treatment_arm]])].copy()
        out["variant"] = (out["segment"] == ARMS[treatment_arm]).map(
            {True: "treatment", False: "control"}
        )
    out = out.rename(
        columns={
            "conversion": "converted",
            "spend": "revenue",
            "history": "pre_experiment_revenue",
            "history_segment": "customer_segment",
        }
    )
    out["experiment_id"] = (
        "hillstrom_abn" if treatment_arm == "all" else f"hillstrom_{treatment_arm}_vs_none"
    )
    columns = [
        "experiment_id",
        "user_id",
        "variant",
        "converted",
        "visit",
        "revenue",
        "pre_experiment_revenue",
        "customer_segment",
        "recency",
        "newbie",
        "channel",
        "zip_code",
        "mens",
        "womens",
    ]
    return out[columns].reset_index(drop=True)
