"""Sequential monitoring and a peeking failure-mode demonstration."""

from __future__ import annotations

from typing import Any

import numpy as np

from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.proportions import two_proportion_ztest, two_proportion_ztest_counts
from experimentiq.sequential.obrien_fleming import lan_demets_obf_bounds

REQUIRED_LOOK_FIELDS = ("n_control", "n_treatment", "conversions_control", "conversions_treatment")


def sequential_monitor(
    looks: list[dict[str, Any]],
    planned_n_total: int,
    alpha: float = 0.05,
    futility_z: float | None = 0.0,
    higher_is_better: bool = True,
    allow_overrun: bool = False,
) -> dict[str, Any]:
    """Evaluate pre-specified interim looks with two-sided O'Brien-Fleming bounds.

    Each look must contain cumulative control/treatment conversion counts and
    sample sizes. Looks that were not planned should not be added after seeing
    the data.

    The efficacy boundary is two-sided and symmetric. Crossing it in the
    positive direction is ``STOP_EFFICACY``; crossing it in the negative
    direction is ``STOP_HARM``. ``futility_z`` is an optional *non-binding*
    futility rule applied from 50% information onward: the experiment is
    flagged for futility when the signed z statistic is below it. Pass
    ``None`` to disable futility monitoring.

    With ``higher_is_better=False`` (a rate that should fall, such as churn),
    "positive" means a lower treatment rate: the reported ``z`` stays
    treatment minus control, and the boundaries are applied to ``-z``.

    Enrolment rarely stops at exactly the planned size. With
    ``allow_overrun=True`` a look beyond ``planned_n_total`` is the final look
    and spends the remaining alpha; otherwise it is rejected.
    """
    if planned_n_total <= 0:
        raise ValidationError("planned_n_total must be positive")
    if not looks:
        raise ValidationError("at least one look is required")
    for i, look in enumerate(looks):
        missing = [k for k in REQUIRED_LOOK_FIELDS if k not in look]
        if missing:
            raise ValidationError(f"look {i + 1} is missing fields: {missing}")
    totals = [int(look["n_control"]) + int(look["n_treatment"]) for look in looks]
    if any(b <= a for a, b in zip(totals, totals[1:], strict=False)):
        raise ValidationError("looks must be cumulative with strictly increasing sample sizes")
    for i, (before, after) in enumerate(zip(looks, looks[1:], strict=False), start=2):
        for arm in ("control", "treatment"):
            if after[f"n_{arm}"] < before[f"n_{arm}"]:
                raise ValidationError(
                    f"look {i} has fewer {arm} users than the look before it; "
                    "looks must be cumulative"
                )
            if after[f"conversions_{arm}"] < before[f"conversions_{arm}"]:
                raise ValidationError(
                    f"look {i} has fewer {arm} conversions than the look before it; "
                    "looks must be cumulative"
                )
    if totals[-1] > planned_n_total and not allow_overrun:
        raise ValidationError(
            "observed sample exceeds planned_n_total; the information fraction would exceed 1"
        )
    fractions = [n / planned_n_total for n in totals]
    n_max = max(planned_n_total, totals[-1])
    bounds = lan_demets_obf_bounds(
        [n / n_max for n in totals],
        alpha=alpha,
        spending_time=[min(t, 1.0) for t in fractions],
    )
    history = []
    decision = "CONTINUE"
    reason = "No boundary crossed at the planned looks."
    stop_look = None
    for i, look in enumerate(looks):
        result = two_proportion_ztest_counts(
            int(look["conversions_control"]),
            int(look["n_control"]),
            int(look["conversions_treatment"]),
            int(look["n_treatment"]),
        )
        z = result.statistic
        if z is None:  # degenerate: zero pooled variance or infinite statistic
            z = 0.0 if result.estimate == 0 else float(np.sign(result.estimate)) * np.inf
        boundary = bounds["z_boundaries"][i]
        z = z if higher_is_better else -z  # oriented so that positive = improvement
        status = "continue"
        # The boundaries assume a normal statistic. With too few expected
        # conversions a look is recorded but cannot stop the experiment.
        valid = bool(result.extras["valid_approximation"])
        if not valid:
            reason = f"Look {i + 1} has too few conversions for the boundary to apply."
        elif z >= boundary:
            status, decision = "stop_efficacy", "STOP_EFFICACY"
            reason = f"Efficacy boundary crossed at look {i + 1}."
        elif z <= -boundary:
            status, decision = "stop_harm", "STOP_HARM"
            reason = f"Harm boundary crossed at look {i + 1}: treatment is significantly worse."
        elif futility_z is not None and fractions[i] >= 0.5 and z < futility_z:
            status, decision = "stop_futility", "STOP_FUTILITY"
            reason = f"Non-binding futility threshold crossed at look {i + 1}."
        if status != "continue":
            stop_look = i + 1
        history.append(
            {
                "look": i + 1,
                "information_fraction": fractions[i],
                "z": result.statistic,
                "p_value_fixed_horizon": result.p_value,
                "z_boundary": boundary,
                "alpha_spent": bounds["alpha_spent_cumulative"][i],
                "estimate": result.estimate,
                "status": status,
                "valid_approximation": valid,
            }
        )
        if stop_look is not None:
            break
    if stop_look is None and fractions[-1] >= 1.0:
        decision = "FINAL_NO_CROSSING"
        reason = (
            "The planned maximum sample size was reached without crossing the efficacy "
            "or harm boundary: the null hypothesis is not rejected."
        )
    observed_n = totals[len(history) - 1]
    return {
        "planned_maximum_sample_size": planned_n_total,
        "interim_looks": history,
        "decision": decision,
        "stopping_reason": reason,
        "stop_look": stop_look,
        "futility_z": futility_z,
        "higher_is_better": higher_is_better,
        "expected_sample_size_note": (
            "Expected sample size depends on the unknown effect. The realized "
            f"sample size at stop or last look is {observed_n}."
        ),
        "bounds": bounds,
        "warning": (
            "Fixed-horizon p-values at interim looks are descriptive only. "
            "Stopping decisions use the sequential boundary."
        ),
    }


def peeking_false_positive_rate(
    n_max: int = 400,
    looks: int = 10,
    n_sims: int = 400,
    alpha: float = 0.05,
    baseline: float = 0.10,
    seed: int = 42,
) -> dict[str, Any]:
    """Monte Carlo Type I error when a fixed-horizon p-value is checked repeatedly."""
    rng = np.random.default_rng(seed)
    peek_reject = 0
    fixed_reject = 0
    obf_reject = 0
    look_ns = np.linspace(n_max / looks, n_max, looks, dtype=int)
    obf = lan_demets_obf_bounds([float(n) / n_max for n in look_ns], alpha=alpha)["z_boundaries"]
    for _ in range(n_sims):
        c = rng.binomial(1, baseline, size=n_max)
        t = rng.binomial(1, baseline, size=n_max)
        peeked = False
        crossed = False
        for k, n in enumerate(look_ns):
            result = two_proportion_ztest(c[:n], t[:n])
            if result.p_value is not None and result.p_value < alpha:
                peeked = True
            if result.statistic is not None and abs(result.statistic) >= obf[k]:
                crossed = True
            if peeked and crossed:
                break
        peek_reject += int(peeked)
        obf_reject += int(crossed)
        final = two_proportion_ztest(c, t)
        fixed_reject += int(final.p_value is not None and final.p_value < alpha)
    peek_rate = peek_reject / n_sims
    fixed_rate = fixed_reject / n_sims
    obf_rate = obf_reject / n_sims

    def _se(rate: float) -> float:
        return float(np.sqrt(rate * (1 - rate) / n_sims))

    se_peek, se_fixed = _se(peek_rate), _se(fixed_rate)
    return {
        "n_sims": n_sims,
        "n_max_per_arm": n_max,
        "n_looks": looks,
        "alpha": alpha,
        "seed": seed,
        "fixed_horizon_type_i": fixed_rate,
        "fixed_horizon_mc_se": se_fixed,
        "repeated_peeking_type_i": peek_rate,
        "repeated_peeking_mc_se": se_peek,
        "obrien_fleming_type_i": obf_rate,
        "obrien_fleming_mc_se": _se(obf_rate),
        "interpretation": (
            "Repeatedly rejecting when a fixed-horizon p-value first drops below "
            "alpha inflates the false-positive rate. The same looks evaluated "
            "against O'Brien-Fleming boundaries keep it near alpha."
        ),
    }
