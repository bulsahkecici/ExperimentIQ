"""Decision engine.

A ship decision requires a valid experiment, a pre-registered policy,
statistical evidence, practical significance, and passing guardrails.
p < 0.05 alone is never sufficient.

Frequentist and Bayesian outputs are reported side by side. The default
policy uses the pre-registered frequentist rule for the confirmatory
decision and Bayesian expected loss as a risk diagnostic, not as a second
chance to declare success.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from experimentiq.types import DecisionLabel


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
) -> Decision:
    """Map evidence to a decision label with explicit reason codes.

    SHIP requires all of: valid data, a pre-registered policy
    (``preregistered=True``), a planned sample size that was reached or a
    valid sequential efficacy stop, an explicit minimum practical effect,
    statistical significance, a confidence interval above the practical
    threshold, passing guardrails, and (optionally) acceptable expected loss.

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

    harm = [g for g in guardrails if g.get("harm")]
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

    p_value = frequentist.get("p_value")
    sign = 1.0 if higher_is_better else -1.0
    # Oriented improvement: positive is better for either direction.
    estimate = sign * float(frequentist.get("estimate") or 0.0)
    ci = frequentist.get("ci") or {}
    ci_low = None
    if isinstance(ci, dict):
        bound = ci.get("low") if higher_is_better else ci.get("high")
        ci_low = None if bound is None else sign * float(bound)
    evidence["improvement"] = estimate
    evidence["improvement_ci_low"] = ci_low
    if seq_decision is not None:
        # In a group-sequential design the fixed-horizon p-value is not
        # calibrated at any look, including the last one (whose boundary is
        # above z_{1-alpha/2}); significance is defined by the boundary.
        significant = seq_decision == "STOP_EFFICACY"
    else:
        significant = p_value is not None and p_value < policy.alpha

    if multiple_testing and multiple_testing.get("primary_rejected") is False:
        significant = False
        reasons.append("MULTIPLE_TESTING_PRIMARY_NOT_REJECTED")

    mpe = policy.minimum_practical_effect
    practical = mpe is not None and estimate >= mpe
    ci_ok = True
    if policy.require_ci_above_mpe and mpe is not None and ci_low is not None:
        ci_ok = ci_low > mpe

    guardrail_ok = True
    if policy.require_guardrails:
        guardrail_ok = all(g.get("non_inferior", True) for g in guardrails)
        if not guardrail_ok:
            reasons.append("GUARDRAIL_NON_INFERIORITY_FAILED")

    bayes_ok = True
    if policy.max_expected_loss is not None and bayesian is not None:
        loss = bayesian.get("expected_loss_ship")
        if loss is not None and loss > policy.max_expected_loss:
            bayes_ok = False
            reasons.append("EXPECTED_LOSS_ABOVE_THRESHOLD")

    if estimate < 0 and significant:
        return Decision(
            DecisionLabel.DO_NOT_SHIP,
            ["NEGATIVE_EFFECT", *reasons],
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

    evidence_ok = significant and (practical or mpe is None) and ci_ok and guardrail_ok and bayes_ok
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
            ["NOT_SIGNIFICANT", *blockers, *reasons],
            "The primary metric did not meet the confirmatory success rule.",
            evidence,
        )

    if significant and mpe is not None and not practical:
        return Decision(
            DecisionLabel.DO_NOT_SHIP,
            ["STATISTICALLY_DETECTABLE_BUT_NOT_PRACTICAL", *reasons],
            "A statistically detectable effect is smaller than the minimum practical effect.",
            evidence,
        )

    return Decision(
        DecisionLabel.INCONCLUSIVE,
        reasons or ["CRITERIA_NOT_MET"],
        "The pre-registered success criteria were not jointly satisfied. p < 0.05 alone is not a ship rule.",
        evidence,
    )
