"""Economic impact estimates with uncertainty.

Projected revenue is not realized revenue. Intervals propagate the
confidence interval of the experimental lift through the traffic and
margin assumptions supplied by the user.

The meaning of ``absolute_lift`` depends on the metric type:

- ``binary``: change in conversion probability per user. Incremental
  conversions are multiplied by ``revenue_per_conversion``.
- ``revenue``: change in revenue per user. It is already a monetary value,
  so it is *not* multiplied by ``revenue_per_conversion``.
- any other continuous metric (sessions, counts, ratios): change in metric
  units per user. A monetary projection is produced only when
  ``value_per_unit`` is supplied.
"""

from __future__ import annotations

from typing import Any

from experimentiq.exceptions import ValidationError


def estimate_impact(
    absolute_lift: float,
    ci_low: float,
    ci_high: float,
    monthly_users: float,
    revenue_per_conversion: float | None = None,
    gross_margin: float = 1.0,
    implementation_cost: float = 0.0,
    horizon_months: int = 12,
    metric_type: str = "binary",
    value_per_unit: float | None = None,
) -> dict[str, Any]:
    if monthly_users < 0 or horizon_months <= 0:
        raise ValidationError("monthly_users must be >= 0 and horizon_months > 0")
    if not 0 <= gross_margin <= 1:
        raise ValidationError("gross_margin must be in [0, 1]")

    if metric_type == "binary":
        unit_value = revenue_per_conversion
        unit_label = "conversions"
    elif metric_type == "revenue":
        unit_value = 1.0
        unit_label = "currency"
    else:
        unit_value = value_per_unit
        unit_label = "metric_units"
    if unit_value is not None and unit_value < 0:
        raise ValidationError("monetary value per unit must be non-negative")

    exposed_user_months = monthly_users * horizon_months

    def _scenario(lift: float) -> dict[str, float | None]:
        incremental_units = lift * exposed_user_months
        if unit_value is None:
            revenue = profit = per_user = None
        else:
            revenue = incremental_units * unit_value
            profit = revenue * gross_margin - implementation_cost
            per_user = lift * unit_value
        return {
            "absolute_lift_per_user": lift,
            "incremental_units": incremental_units,
            "incremental_conversions": incremental_units if metric_type == "binary" else None,
            "incremental_revenue": revenue,
            "revenue_per_user": per_user,
            "incremental_gross_profit": profit,
        }

    base = _scenario(absolute_lift)
    worst = _scenario(ci_low)
    best = _scenario(ci_high)
    notes = [
        "Best/worst cases use the experimental confidence interval.",
        "These figures are projections under the stated traffic assumptions, not realized revenue.",
        "The projection assumes the full monthly population would receive the treatment.",
    ]
    if unit_value is None:
        notes.append(
            "No monetary value per unit was supplied, so only metric-unit changes are projected."
        )
    return {
        "metric_type": metric_type,
        "unit": unit_label,
        "value_per_unit": unit_value,
        "horizon_months": horizon_months,
        "monthly_users": monthly_users,
        "revenue_per_conversion": revenue_per_conversion,
        "gross_margin": gross_margin,
        "implementation_cost": implementation_cost,
        "base": base,
        "worst": worst,
        "best": best,
        "incremental_revenue_base": base["incremental_revenue"],
        "uncertainty_note": " ".join(notes),
    }
