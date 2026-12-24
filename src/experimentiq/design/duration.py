"""Experiment duration estimation from traffic and planned sample size."""

from __future__ import annotations

from math import ceil
from typing import Any

from experimentiq.exceptions import ValidationError


def estimate_duration(
    n_total: int,
    daily_traffic: float,
    traffic_fraction: float = 1.0,
    min_days: int = 7,
    weekly_cycle: bool = True,
) -> dict[str, Any]:
    if n_total <= 0:
        raise ValidationError("n_total must be positive")
    if daily_traffic <= 0:
        raise ValidationError("daily_traffic must be positive")
    if not 0 < traffic_fraction <= 1:
        raise ValidationError("traffic_fraction must be in (0, 1]")
    usable = daily_traffic * traffic_fraction
    raw_days = n_total / usable
    days = max(min_days, int(ceil(raw_days)))
    if weekly_cycle:
        days = int(ceil(days / 7) * 7)
    return {
        "n_total": n_total,
        "daily_traffic": daily_traffic,
        "traffic_fraction": traffic_fraction,
        "usable_daily_units": usable,
        "raw_days": raw_days,
        "planned_days": days,
        "min_days": min_days,
        "weekly_cycle": weekly_cycle,
        "notes": [
            "Duration is driven by randomization units, not event rows.",
            "A full weekly cycle reduces day-of-week confounding.",
        ],
    }
