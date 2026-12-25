"""Pre-registered look times of a group-sequential design.

A Lan-DeMets spending function does not need the number or the times of the looks in
advance: the Type I error is kept for any times that do not depend on the observed
effect. It is not kept in general when the analyst sees a promising look and chooses
the next one because of it. A schedule that is frozen before the data arrive removes
that choice, so each look has to match a planned one.
"""

from __future__ import annotations

import math
from typing import Any

from experimentiq.exceptions import ValidationError

# Enrolment does not stop at an exact number of users.
LOOK_TOLERANCE = 0.05


def parse_schedule(value: Any) -> list[float] | None:
    """Planned information fractions, or None when the plan has no schedule."""
    if value is None or value == []:
        return None
    if not isinstance(value, list | tuple) or not all(
        isinstance(t, int | float) and not isinstance(t, bool) and math.isfinite(t) for t in value
    ):
        raise ValidationError("information_fractions must be a list of numbers")
    fractions = [float(t) for t in value]
    increasing = all(a < b for a, b in zip(fractions, fractions[1:], strict=False))
    if fractions[0] <= 0 or fractions[-1] != 1 or not increasing:
        raise ValidationError(
            "information_fractions must increase, start above 0 and end at 1, such as [0.5, 1]"
        )
    return fractions


def check_schedule(totals: list[int], schedule: list[float], planned: int) -> None:
    """Match every look to a later planned one, or raise.

    A look may be skipped. The last planned look needs the full sample.
    """
    remaining = list(schedule)
    for number, n in enumerate(totals, start=1):
        if not remaining:
            raise ValidationError(f"look {number} is not in the plan: all planned looks are taken")
        observed = n / planned
        nearest = min(remaining, key=lambda t: abs(t - observed))
        if observed >= 1:
            matches = True
            nearest = remaining[-1]
        else:
            matches = nearest < 1 and abs(nearest - observed) <= LOOK_TOLERANCE
        if not matches:
            times = ", ".join(f"{t * planned:,.0f} users ({t:.0%})" for t in remaining)
            raise ValidationError(
                f"this dataset has {n:,} users, which is not a planned look. "
                f"Remaining planned looks: {times}. Nothing was analysed."
            )
        remaining = [t for t in remaining if t > nearest]
