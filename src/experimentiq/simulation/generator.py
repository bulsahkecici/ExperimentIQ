"""Synthetic experiment generator with known ground truth."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_experiment(
    n_users: int = 2000,
    baseline: float = 0.10,
    absolute_effect: float = 0.0,
    allocation: float = 0.5,
    seed: int = 42,
    scenario: str = "aa",
    n_variants: int = 2,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    user_id = np.array([f"u{i:06d}" for i in range(n_users)])
    if scenario == "unequal":
        allocation = 0.7
    if scenario == "srm":
        allocation = 0.65
    variants = ["control"] + [f"treatment{'' if i == 1 else i}" for i in range(1, n_variants)]
    if n_variants == 2:
        variants = ["control", "treatment"]
        assigned = np.where(rng.random(n_users) < allocation, "treatment", "control")
    else:
        assigned = rng.choice(variants, size=n_users)

    pre_revenue = rng.lognormal(mean=2.0, sigma=0.6, size=n_users)
    pre_sessions = rng.poisson(3.0, size=n_users)
    device = rng.choice(["mobile", "desktop", "tablet"], size=n_users, p=[0.6, 0.3, 0.1])
    country = rng.choice(["TR", "US", "DE", "GB"], size=n_users)
    segment = rng.choice(["new", "returning", "vip"], size=n_users, p=[0.4, 0.45, 0.15])

    if scenario == "simpson":
        # Treatment share depends on device (80% on mobile, 20% elsewhere), so the
        # pooled comparison is confounded by device. Assignment is fixed here,
        # *before* outcomes are generated, so labels match the treatment received.
        share = np.where(device == "mobile", 0.8, 0.2)
        assigned = np.where(rng.random(n_users) < share, "treatment", "control")

    effect = absolute_effect
    if scenario in {"aa", "zero"}:
        effect = 0.0
    elif scenario == "positive":
        effect = abs(absolute_effect) if absolute_effect else 0.03
    elif scenario == "negative":
        effect = -abs(absolute_effect) if absolute_effect else -0.03
    elif scenario == "small":
        effect = 0.005

    p = np.full(n_users, baseline)
    treated = assigned != "control"
    p = np.clip(p + treated * effect, 0.001, 0.999)

    if scenario == "hte":
        p = np.clip(baseline + treated * np.where(segment == "vip", 0.08, 0.005), 0.001, 0.999)
    if scenario == "simpson":
        # Within every device the treatment adds +0.01, but mobile has a much lower
        # baseline and receives most of the treatment, so the pooled difference is
        # negative (Simpson's paradox).
        effect = 0.01
        p = np.where(device == "mobile", 0.05, 0.20)
        p = np.clip(p + treated * effect, 0.001, 0.999)

    converted = rng.binomial(1, p)
    if scenario == "heavy_tail":
        revenue = converted * rng.lognormal(mean=3.0, sigma=1.4, size=n_users)
    elif scenario == "zero_inflated":
        revenue = converted * rng.lognormal(mean=2.5, sigma=0.8, size=n_users)
    else:
        revenue = converted * rng.lognormal(mean=2.2, sigma=0.4, size=n_users)

    sessions = rng.poisson(1.5 + converted, size=n_users)
    start = pd.Timestamp("2026-01-01", tz="UTC")
    assignment_ts = start + pd.to_timedelta(rng.integers(0, 7, size=n_users), unit="D")
    event_ts = assignment_ts + pd.to_timedelta(rng.integers(1, 10, size=n_users), unit="D")

    frame = pd.DataFrame(
        {
            "experiment_id": "synthetic",
            "user_id": user_id,
            "variant": assigned,
            "assignment_timestamp": assignment_ts,
            "event_timestamp": event_ts,
            "converted": converted,
            "revenue": revenue,
            "session_count": sessions,
            "device_type": device,
            "country": country,
            "customer_segment": segment,
            "pre_experiment_revenue": pre_revenue,
            "pre_experiment_sessions": pre_sessions,
            "pre_experiment_conversions": rng.binomial(1, 0.08, size=n_users),
        }
    )
    if scenario == "missing":
        mask = rng.random(n_users) < 0.05
        frame.loc[mask, "revenue"] = np.nan
    if scenario == "repeated":
        extra = frame.sample(frac=0.3, random_state=seed).copy()
        extra["event_timestamp"] = extra["event_timestamp"] + pd.Timedelta(days=1)
        extra["converted"] = 0
        extra["revenue"] = 0.0
        frame = pd.concat([frame, extra], ignore_index=True)
    if scenario == "clustered":
        frame["cluster_id"] = (np.arange(len(frame)) // 10).astype(str)
    frame.attrs["ground_truth_effect"] = effect
    frame.attrs["scenario"] = scenario
    return frame


def generate_cuped_data(
    n: int = 2000,
    rho: float = 0.6,
    effect: float = 0.2,
    seed: int = 42,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, size=n)
    noise = rng.normal(0, 1, size=n)
    y0 = rho * x + np.sqrt(max(1 - rho**2, 0)) * noise
    variant = np.where(rng.random(n) < 0.5, "treatment", "control")
    y = y0 + (variant == "treatment") * effect
    return pd.DataFrame(
        {
            "variant": variant,
            "revenue": y,
            "pre_experiment_revenue": x,
        }
    )
