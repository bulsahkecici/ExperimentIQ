"""Decision engine.

A ship decision requires a valid experiment, a pre-registered policy,
statistical evidence, practical significance, and passing guardrails.
p < 0.05 alone is never sufficient.

Frequentist and Bayesian outputs are reported side by side. The default
policy uses the pre-registered frequentist rule for the confirmatory
decision. Bayesian expected loss can only veto a SHIP, and only when the policy
sets a limit; it is not a second chance to declare success.

The rule fails closed: missing or malformed evidence counts against SHIP.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from experimentiq.exceptions import ValidationError
from experimentiq.types import DecisionLabel, as_bool


def _is_number(value: Any) -> bool:
    """True for a finite real number. Booleans and text do not count as evidence."""
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _interval_problem(ci: Any, estimate: float | None) -> str | None:
    """Reason code when ``ci`` cannot support a decision, else None."""
    if not ci:
        return "MISSING_CONFIDENCE_INTERVAL"
    if not isinstance(ci, dict):
        return "INVALID_CONFIDENCE_INTERVAL"
    low, high = ci.get("low"), ci.get("high")
    if low is None or high is None:
        return "MISSING_CONFIDENCE_INTERVAL"
    if not (_is_number(low) and _is_number(high)) or low >= high:
        # An interval of zero width means that no uncertainty was measured.
        return "INVALID_CONFIDENCE_INTERVAL"
    slack = 1e-9 * max(1.0, abs(low), abs(high))
    if estimate is not None and not low - slack <= estimate <= high + slack:
        return "INVALID_CONFIDENCE_INTERVAL"
    return None


def _expected_loss_problem(
    bayesian: dict[str, Any] | None, limit: float, supported: bool
) -> str | None:
    """Reason code when the expected loss is not known to be within ``limit``."""
    if not supported:
        return "UNSUPPORTED_BAYESIAN_METRIC"
    if not bayesian or bayesian.get("error"):
        return "MISSING_BAYESIAN_EVIDENCE"
    loss = bayesian.get("expected_loss_ship")
    if loss is None:
        return "MISSING_EXPECTED_LOSS"
    if not _is_number(loss) or loss < 0:
        return "INVALID_EXPECTED_LOSS"
    return "EXPECTED_LOSS_ABOVE_THRESHOLD" if loss > limit else None


def guardrail_problem(result: Any) -> str | None:
    """Reason code when a guardrail result does not show non-inferiority, else None."""
    if not isinstance(result, dict):
        return "GUARDRAIL_RESULT_INVALID"
    if result.get("error"):
        return "GUARDRAIL_NOT_EVALUATED"
    verdict = result.get("non_inferior")
    if verdict is None:
        return "GUARDRAIL_RESULT_MISSING"
    if not isinstance(verdict, bool):
        return "GUARDRAIL_RESULT_INVALID"
    ci = result.get("ci") or {}
    numbers = [result.get("p_value"), result.get("estimate"), ci.get("low"), ci.get("high")]
    if any(value is not None and not _is_number(value) for value in numbers):
        return "GUARDRAIL_RESULT_INVALID"
    return None if verdict else "GUARDRAIL_NON_INFERIORITY_FAILED"


def _guardrail_key(spec: dict[str, Any]) -> tuple[str, float, bool]:
    return (
        str(spec.get("metric")),
        round(float(spec.get("margin", math.inf)), 12),
        as_bool(spec.get("higher_is_better")),
    )


def _guardrail_problems(
    guardrails: list[dict[str, Any]], planned: list[dict[str, Any]] | None
) -> list[str]:
    problems = [guardrail_problem(g) for g in guardrails]
    if planned:
        evaluated = {_guardrail_key(g) for g in guardrails if isinstance(g, dict)}
        if any(_guardrail_key(spec) not in evaluated for spec in planned):
            problems.append("GUARDRAIL_NOT_EVALUATED")
    return list(dict.fromkeys(p for p in problems if p))


EXPLANATIONS = {
    "SAMPLE_GREW_AFTER_INTERIM_RESULTS": (
        "The sample was extended beyond the plan after results had been seen, "
        "so the p-value no longer has its nominal error rate."
    ),
    "MISSING_CONFIDENCE_INTERVAL": "The confidence interval is missing.",
    "INVALID_CONFIDENCE_INTERVAL": "The confidence interval is malformed or has no width.",
    "PRACTICAL_EFFECT_NOT_CONFIRMED": (
        "The confidence interval still includes effects below the minimum practical effect."
    ),
    "INVALID_P_VALUE": "The p-value is missing or not a probability.",
    "INVALID_ESTIMATE": "The effect estimate is missing or not finite.",
    "NORMAL_APPROXIMATION_NOT_VALID": (
        "The sample is too small, or too skewed for arms of different size, for the "
        "approximation behind this test."
    ),
    "MISSING_BAYESIAN_EVIDENCE": (
        "The plan limits the expected loss, but there is no Bayesian result to check it."
    ),
    "MISSING_EXPECTED_LOSS": "The plan limits the expected loss, but it was not computed.",
    "INVALID_EXPECTED_LOSS": "The expected loss is not a finite, non-negative number.",
    "EXPECTED_LOSS_ABOVE_THRESHOLD": "The expected loss is above the planned limit.",
    "UNSUPPORTED_BAYESIAN_METRIC": (
        "The plan limits the expected loss, which is not available for ratio metrics and "
        "cluster-randomized experiments."
    ),
    "GUARDRAIL_NOT_EVALUATED": "A planned guardrail was not evaluated.",
    "GUARDRAIL_RESULT_MISSING": "A guardrail result has no verdict.",
    "GUARDRAIL_RESULT_INVALID": "A guardrail result is malformed.",
    "GUARDRAIL_NON_INFERIORITY_FAILED": (
        "A guardrail was not shown to stay within its tolerated margin."
    ),
}


@dataclass(slots=True)
class DecisionPolicy:
    """Pre-registered decision rule.

    ``minimum_practical_effect`` is in the units of the primary estimate
    (absolute difference). It has no default on purpose: without an explicit
    practical threshold the engine will not recommend SHIP, because that would
    reduce the rule to "p < alpha".
    """

    alpha: float = 0.05
    minimum_practical_effect: float | None = None
    require_ci_above_mpe: bool = True
    max_expected_loss: float | None = None
    require_guardrails: bool = True
    require_planned_sample: bool = True

    def __post_init__(self) -> None:
        limit = self.max_expected_loss
        if limit is not None and not (_is_number(limit) and limit >= 0):
            raise ValidationError("max_expected_loss must be a finite, non-negative number")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Decision:
    label: DecisionLabel
    reason_codes: list[str] = field(default_factory=list)
    explanation: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["label"] = self.label.value
        return payload


def _without_effect_size(problems: list[str]) -> list[str]:
    """Drop the code that only repeats that the effect is absent, small or negative."""
    return [p for p in problems if p != "PRACTICAL_EFFECT_NOT_CONFIRMED"]


def _explain(summary: str, problems: list[str]) -> str:
    details = [EXPLANATIONS[p] for p in _without_effect_size(problems)]
    if not details and problems:
        details = [EXPLANATIONS["PRACTICAL_EFFECT_NOT_CONFIRMED"]]
    return " ".join([summary, *details])


def decide(
    *,
    quality: dict[str, Any],
    frequentist: dict[str, Any],
    bayesian: dict[str, Any] | None,
    guardrails: list[dict[str, Any]],
    planned_sample_size: int | None,
    observed_sample_size: int,
    policy: DecisionPolicy | None = None,
    sequential: dict[str, Any] | None = None,
    economic: dict[str, Any] | None = None,
    multiple_testing: dict[str, Any] | None = None,
    preregistered: bool = False,
    higher_is_better: bool = True,
    planned_guardrails: list[dict[str, Any]] | None = None,
    bayesian_supported: bool = True,
    design_problems: list[str] | None = None,
) -> Decision:
    """Map evidence to a decision label with explicit reason codes.

    SHIP requires all of: valid data, a pre-registered policy
    (``preregistered=True``), a planned sample size that was reached or a
    valid sequential efficacy stop, an explicit minimum practical effect,
    statistical significance, a confidence interval above the practical
    threshold, passing guardrails, and (optionally) acceptable expected loss.

    The rule fails closed: evidence that the policy asks for and that is missing,
    not finite, or malformed counts against SHIP, with a reason code that names it.
    ``planned_guardrails`` are the pre-registered specifications; each needs a
    result with the same metric, margin and direction. ``bayesian_supported`` is
    False for metrics that have no Bayesian analysis. ``design_problems`` are reason
    codes (keys of ``EXPLANATIONS``) for departures from the plan that rule out SHIP.

    ``frequentist`` holds treatment minus control in natural units. With
    ``higher_is_better=False`` the rule is applied to the improvement
    ``-(treatment - control)``: the minimum practical effect is the required
    reduction, and the interval bound that must clear it is ``-ci.high``.
    """
    policy = policy or DecisionPolicy()
    reasons: list[str] = []
    planned = planned_sample_size if planned_sample_size and planned_sample_size > 0 else None
    evidence = {
        "quality_passed": quality.get("passed"),
        "p_value": frequentist.get("p_value"),
        "estimate": frequentist.get("estimate"),
        "ci": frequentist.get("ci"),
        "planned_sample_size": planned,
        "observed_sample_size": observed_sample_size,
        "preregistered": preregistered,
        "higher_is_better": higher_is_better,
        "policy": policy.to_dict(),
    }

    if quality.get("blocks_decision"):
        return Decision(
            DecisionLabel.INVALID_EXPERIMENT,
            ["QUALITY_BLOCK", *quality.get("blocking_checks", [])],
            "Critical data-quality failures invalidate the experiment. No ship recommendation is issued.",
            evidence,
        )

    harm = [g for g in guardrails if isinstance(g, dict) and g.get("harm")]
    if harm:
        return Decision(
            DecisionLabel.STOP_FOR_HARM,
            ["GUARDRAIL_HARM"],
            "A guardrail metric crossed its harm threshold.",
            {**evidence, "guardrails": guardrails},
        )

    seq_decision = (sequential or {}).get("decision")
    if seq_decision == "STOP_HARM":
        return Decision(
            DecisionLabel.STOP_FOR_HARM,
            ["SEQUENTIAL_HARM_BOUNDARY"],
            "The primary metric crossed the sequential boundary in the harmful direction.",
            {**evidence, "sequential": sequential},
        )

    sequential_stop = seq_decision in {"STOP_EFFICACY", "STOP_FUTILITY"}
    planned_reached = planned is not None and observed_sample_size >= planned
    if policy.require_planned_sample and planned is not None and not planned_reached:
        if sequential_stop:
            reasons.append("SEQUENTIAL_STOP")
        else:
            return Decision(
                DecisionLabel.CONTINUE_EXPERIMENT,
                ["SAMPLE_SIZE_INCOMPLETE"],
                "The planned sample size has not been reached and no valid sequential stop occurred.",
                evidence,
            )

    problems: list[str] = list(design_problems or [])
    p_value = frequentist.get("p_value")
    p_known = _is_number(p_value) and 0 <= float(p_value) <= 1  # type: ignore[arg-type]
    if not p_known:
        problems.append("INVALID_P_VALUE")
    raw_estimate = frequentist.get("estimate")
    if not _is_number(raw_estimate):
        problems.append("INVALID_ESTIMATE")
        raw_estimate = None
    sign = 1.0 if higher_is_better else -1.0
    # Oriented improvement: positive is better for either direction.
    estimate = 0.0 if raw_estimate is None else sign * float(raw_estimate)
    ci = frequentist.get("ci")
    ci_problem = _interval_problem(ci, raw_estimate)
    ci_low = None
    if ci_problem is None:
        ci_low = sign * float(ci["low"] if higher_is_better else ci["high"])  # type: ignore[index]
    evidence["improvement"] = estimate
    evidence["improvement_ci_low"] = ci_low
    if seq_decision is not None:
        # In a group-sequential design the fixed-horizon p-value is not
        # calibrated at any look, including the last one (whose boundary is
        # above z_{1-alpha/2}); significance is defined by the boundary.
        significant = seq_decision == "STOP_EFFICACY"
    else:
        significant = p_known and float(p_value) < policy.alpha  # type: ignore[arg-type]

    unreliable = (frequentist.get("extras") or {}).get("valid_approximation") is False
    if unreliable:
        # Neither a benefit nor a harm can be claimed from such a test.
        significant = False

    if multiple_testing and multiple_testing.get("primary_rejected") is False:
        significant = False
        reasons.append("MULTIPLE_TESTING_PRIMARY_NOT_REJECTED")

    mpe = policy.minimum_practical_effect
    practical = mpe is not None and estimate >= mpe
    if policy.require_ci_above_mpe:
        if ci_problem is not None:
            problems.append(ci_problem)
        elif mpe is not None and ci_low is not None and ci_low <= mpe:
            problems.append("PRACTICAL_EFFECT_NOT_CONFIRMED")
    if unreliable:
        problems.append("NORMAL_APPROXIMATION_NOT_VALID")
    if policy.require_guardrails:
        problems.extend(_guardrail_problems(guardrails, planned_guardrails))
    if policy.max_expected_loss is not None:
        loss_problem = _expected_loss_problem(
            bayesian, policy.max_expected_loss, bayesian_supported
        )
        if loss_problem is not None:
            problems.append(loss_problem)

    if estimate < 0 and significant:
        return Decision(
            DecisionLabel.DO_NOT_SHIP,
            ["NEGATIVE_EFFECT", *reasons, *_without_effect_size(problems)],
            "The primary metric moved in the harmful direction with statistical evidence.",
            evidence,
        )

    blockers = []
    if not preregistered:
        blockers.append("NOT_PREREGISTERED")
    if mpe is None:
        blockers.append("NO_PRACTICAL_THRESHOLD")
    if policy.require_planned_sample and planned is None:
        blockers.append("NO_PLANNED_SAMPLE_SIZE")

    evidence_ok = significant and (practical or mpe is None) and not problems
    if evidence_ok and blockers:
        return Decision(
            DecisionLabel.INCONCLUSIVE,
            [*blockers, *reasons],
            (
                "The observed evidence is favourable, but the analysis is exploratory: "
                "SHIP requires a pre-registered plan with an explicit minimum practical "
                "effect and planned sample size."
            ),
            evidence,
        )

    if evidence_ok:
        guardrail_code = "GUARDRAILS_OK" if guardrails else "GUARDRAILS_NOT_CONFIGURED"
        reasons.extend(["PRIMARY_SIGNIFICANT", "PRACTICAL_EFFECT", guardrail_code, "QUALITY_OK"])
        extra = ""
        revenue = (economic or {}).get("incremental_revenue_base")
        if revenue is not None:
            extra = (
                f" Projected incremental revenue is {revenue:,.0f} under the stated traffic "
                "assumptions; this is a projection, not realized revenue."
            )
        return Decision(
            DecisionLabel.SHIP,
            reasons,
            "The experiment is valid, the primary metric meets the pre-registered statistical and practical criteria, and guardrails hold."
            + extra,
            evidence,
        )

    if not significant and (planned_reached or planned is None):
        return Decision(
            DecisionLabel.INCONCLUSIVE,
            ["NOT_SIGNIFICANT", *blockers, *reasons, *_without_effect_size(problems)],
            _explain("The primary metric did not meet the confirmatory success rule.", problems),
            evidence,
        )

    if significant and mpe is not None and not practical:
        return Decision(
            DecisionLabel.DO_NOT_SHIP,
            [
                "STATISTICALLY_DETECTABLE_BUT_NOT_PRACTICAL",
                *reasons,
                *_without_effect_size(problems),
            ],
            "A statistically detectable effect is smaller than the minimum practical effect.",
            evidence,
        )

    return Decision(
        DecisionLabel.INCONCLUSIVE,
        [*blockers, *reasons, *problems] or ["CRITERIA_NOT_MET"],
        _explain(
            "The success criteria were not jointly satisfied. p < 0.05 alone is not a ship rule.",
            problems,
        ),
        evidence,
    )
