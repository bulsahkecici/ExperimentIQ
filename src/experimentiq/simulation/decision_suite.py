"""End-to-end simulations: raw data in, decision out, with a known truth.

Every repetition runs the same pipeline as the application. The scenarios measure what
matters for the user of a decision: how often a change without the required benefit is
shipped, and how often a harmless one is stopped for harm, next to bias, RMSE,
Type I error, power and coverage.

A *false SHIP* is a SHIP although the true improvement does not exceed the minimum
practical effect or a guardrail is truly at its margin. A *false STOP_FOR_HARM* is that
label although no guardrail is worse than its margin and the primary effect is not
negative.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from experimentiq.decision.engine import DecisionPolicy, decide
from experimentiq.design.power import power_binary
from experimentiq.pipeline import analyze_experiment
from experimentiq.simulation.criteria import (
    CONFIDENCE,
    LIMITS,
    check_power,
    check_rate,
    overall_status,
    rate,
)
from experimentiq.version import __version__

ARMS = ("control", "treatment")


@dataclass(slots=True)
class Outcome:
    """What one simulated experiment concluded, compared with the truth."""

    label: str
    estimate: float | None = None
    rejected: bool | None = None
    covered: bool | None = None


Simulator = Callable[[np.random.Generator], Outcome]


@dataclass(frozen=True, slots=True)
class Scenario:
    """A simulated design and the criteria that apply to it."""

    description: str
    simulate: Simulator
    truth: float  # true difference, treatment minus control
    checks: tuple[str, ...]
    ship_is_false: bool = True
    harm_is_false: bool = True
    power: float | None = None
    repetitions: int | None = None  # overrides the mode, for expected rates of zero
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def _assign(n_control: int, n_treatment: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "user_id": np.arange(n_control + n_treatment),
            "variant": np.repeat(ARMS, [n_control, n_treatment]),
        }
    )


def _plan(n: int, mpe: float, share: float = 0.5, **extra: Any) -> dict[str, Any]:
    return {
        "planned_sample_size": n,
        "minimum_practical_effect": mpe,
        "preregistered": True,
        "expected_allocation": {"control": 1 - share, "treatment": share},
        **extra,
    }


def _outcome(result: dict[str, Any], truth: float, alpha: float = 0.05) -> Outcome:
    test = result["analysis"]["frequentist"]
    label = result["decision"]["label"]
    if test is None:
        return Outcome(label)
    ci, p_value = test["ci"], test["p_value"]
    return Outcome(
        label,
        estimate=test["estimate"],
        rejected=p_value is not None and p_value < alpha,
        covered=ci is not None and ci["low"] <= truth <= ci["high"],
    )


# --- One-look designs ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Binary:
    n_control: int
    n_treatment: int
    baseline: float
    effect: float
    mpe: float

    def __call__(self, rng: np.random.Generator) -> Outcome:
        frame = _assign(self.n_control, self.n_treatment)
        rates = np.where(frame["variant"] == "treatment", self.effect, 0.0) + self.baseline
        frame["converted"] = rng.binomial(1, rates)
        n = len(frame)
        plan = _plan(n, self.mpe, self.n_treatment / n)
        return _outcome(analyze_experiment(frame, experiment=plan), self.effect)


@dataclass(frozen=True, slots=True)
class Revenue:
    """Revenue per user: a share of buyers with log-normal orders."""

    n_control: int
    n_treatment: int
    buyers: float
    sigma: float
    lift: float = 0.0  # relative
    mpe_share: float = 0.0  # minimum practical effect relative to the control mean

    @property
    def mean(self) -> float:
        return self.buyers * float(np.exp(3 + self.sigma**2 / 2))

    def __call__(self, rng: np.random.Generator) -> Outcome:
        frame = _assign(self.n_control, self.n_treatment)
        n = len(frame)
        orders = rng.binomial(1, self.buyers, n) * rng.lognormal(3, self.sigma, n)
        frame["revenue"] = orders * np.where(frame["variant"] == "treatment", 1 + self.lift, 1.0)
        plan = _plan(
            n,
            self.mpe_share * self.mean,
            self.n_treatment / n,
            primary_metric="revenue",
            metric_type="revenue",
        )
        return _outcome(analyze_experiment(frame, experiment=plan), self.lift * self.mean)


def ratio_metric(rng: np.random.Generator) -> Outcome:
    """Clicks per visit when the visits of a user are correlated."""
    frame = _assign(1000, 1000)
    visits = rng.poisson(3, 2000)
    frame["ratio_denominator"] = visits
    frame["ratio_numerator"] = rng.binomial(visits, rng.beta(2, 6, 2000))
    plan = _plan(2000, 0.0, primary_metric="ctr", metric_type="ratio")
    return _outcome(analyze_experiment(frame, experiment=plan), 0.0)


@dataclass(frozen=True, slots=True)
class Clustered:
    """Clusters of unequal size with a shared random effect, and a guardrail at its margin."""

    clusters_per_arm: int
    effect: float = 0.0
    margin: float | None = None

    def __call__(self, rng: np.random.Generator) -> Outcome:
        k = 2 * self.clusters_per_arm
        size = rng.integers(20, 120, k)
        cluster = np.repeat(np.arange(k), size)
        treated = cluster >= self.clusters_per_arm
        rate_by_cluster = np.clip(rng.normal(0.3, 0.06, k), 0.02, 0.9)
        frame = pd.DataFrame(
            {
                "user_id": np.arange(cluster.size),
                "store": cluster,
                "variant": np.where(treated, "treatment", "control"),
                "converted": rng.binomial(1, rate_by_cluster[cluster] + self.effect * treated),
            }
        )
        plan = _plan(k, 0.0, randomization_unit="store")
        if self.margin is not None:
            shift = rng.normal(0, 0.1, k)[cluster]
            noise = rng.normal(1, 0.3, cluster.size)
            frame["latency"] = noise + shift + self.margin * treated
            plan["guardrails"] = [
                {"metric": "latency", "margin": self.margin, "higher_is_better": False}
            ]
        return _outcome(analyze_experiment(frame, experiment=plan), self.effect)


@dataclass(frozen=True, slots=True)
class Guardrails:
    """A real benefit together with guardrails; the first one is truly at its margin."""

    n_per_arm: int = 2000
    n_guardrails: int = 3

    def __call__(self, rng: np.random.Generator) -> Outcome:
        frame = _assign(self.n_per_arm, self.n_per_arm)
        treated = (frame["variant"] == "treatment").to_numpy()
        frame["converted"] = rng.binomial(1, np.where(treated, 0.22, 0.10))
        frame["refund"] = rng.binomial(1, np.where(treated, 0.07, 0.05))
        for i in range(1, self.n_guardrails):
            frame[f"latency{i}"] = rng.normal(10, 1, len(frame))
        specs = [{"metric": "refund", "margin": 0.02, "higher_is_better": False}]
        specs += [
            {"metric": f"latency{i}", "margin": 0.2, "higher_is_better": False}
            for i in range(1, self.n_guardrails)
        ]
        plan = _plan(len(frame), 0.01, guardrails=specs)
        return _outcome(analyze_experiment(frame, experiment=plan), 0.12)


@dataclass(frozen=True, slots=True)
class ManyArms:
    arms: int = 3
    n_per_arm: int = 800

    def __call__(self, rng: np.random.Generator) -> Outcome:
        labels = ["control", *[f"arm{i + 1}" for i in range(self.arms)]]
        n = self.n_per_arm * len(labels)
        frame = pd.DataFrame(
            {
                "user_id": np.arange(n),
                "variant": np.repeat(labels, self.n_per_arm),
                "converted": rng.binomial(1, 0.10, n),
            }
        )
        plan = _plan(n, 0.0, treatment_labels=labels[1:])
        plan["expected_allocation"] = {label: 1 / len(labels) for label in labels}
        result = analyze_experiment(frame, experiment=plan)
        rows = result["analysis"]["arms"]
        return Outcome(
            result["decision"]["label"],
            rejected=any(row["rejected_holm"] for row in rows),
            covered=all(row["ci"]["low"] <= 0 <= row["ci"]["high"] for row in rows),
        )


# --- Missing evidence ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MissingEvidence:
    """Overwhelming evidence from which one required part was removed."""

    part: str

    def __call__(self, rng: np.random.Generator) -> Outcome:
        effect = rng.uniform(0.05, 0.3)
        evidence: dict[str, Any] = {
            "estimate": effect,
            "p_value": 10 ** -rng.uniform(4, 30),
            "ci": {"low": effect * 0.8, "high": effect * 1.2},
        }
        bayes: dict[str, Any] | None = {"expected_loss_ship": 1e-6}
        broken = [None, float("nan"), float("inf")][rng.integers(3)]
        if self.part == "ci":
            field_name = ["low", "high", None][rng.integers(3)]
            if field_name is None:
                evidence["ci"] = None
            else:
                evidence["ci"][field_name] = broken
        else:
            bayes = [None, {}, {"error": "failed"}, {"expected_loss_ship": broken}][rng.integers(4)]
        decision = decide(
            quality={"passed": True, "blocks_decision": False},
            frequentist=evidence,
            bayesian=bayes,
            guardrails=[],
            planned_sample_size=1000,
            observed_sample_size=1000,
            policy=DecisionPolicy(minimum_practical_effect=0.01, max_expected_loss=0.001),
            preregistered=True,
        )
        return Outcome(decision.label.value)


# --- Several looks ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Sequential:
    """O'Brien-Fleming looks at growing data until the experiment stops.

    ``timing`` is ``planned`` (five equal looks, frozen in the plan) or ``chosen``: the
    analyst has no schedule, looks again soon after a promising result, and waits after
    a poor one.
    """

    effect: float
    mpe: float
    timing: str = "planned"
    guardrail_at_margin: bool = False
    n_max: int = 4000

    def __call__(self, rng: np.random.Generator) -> Outcome:
        half = self.n_max // 2
        order = np.arange(half)
        frame = _assign(half, half)
        frame["entered"] = np.concatenate([order, order])
        treated = (frame["variant"] == "treatment").to_numpy()
        frame["converted"] = rng.binomial(1, 0.10 + self.effect * treated)
        plan = _plan(self.n_max, self.mpe, stopping_rule="obrien_fleming")
        if self.guardrail_at_margin:
            frame["latency"] = rng.normal(10, 1, len(frame)) + 0.05 * treated
            plan["guardrails"] = [{"metric": "latency", "margin": 0.05, "higher_is_better": False}]
        if self.timing == "planned":
            plan["information_fractions"] = [0.2, 0.4, 0.6, 0.8, 1.0]
        looks: list[dict[str, Any]] = []
        share = 0.2
        while True:
            data = frame.loc[frame["entered"] < round(share * half)].drop(columns="entered")
            result = analyze_experiment(data, experiment=plan, prior_looks=looks)
            sequential = result["analysis"]["sequential"]
            if sequential is None or result["decision"]["label"] != "CONTINUE_EXPERIMENT":
                break
            looks.append(sequential["current_look"])
            share = self._next(share, sequential["interim_looks"][-1])
        outcome = _outcome(result, self.effect)
        stop = None if sequential is None else sequential["decision"]
        outcome.rejected = stop in {"STOP_EFFICACY", "STOP_HARM"}
        return outcome

    def _next(self, share: float, look: dict[str, Any]) -> float:
        if self.timing == "planned":
            return round(share + 0.2, 10)
        closeness = abs(look["z"] or 0.0) / look["z_boundary"]
        step = 0.02 if closeness > 0.7 else 0.1 if closeness > 0.4 else 0.4
        return min(round(share + step, 10), 1.0)


@dataclass(frozen=True, slots=True)
class ExtendedHorizon:
    """Fixed horizon: the analyst sees interim results and extends an unlucky sample.

    ``limit`` is the largest sample relative to the plan. Beyond 110% the engine refuses
    to confirm; within it, the analyst extends whenever the interim result is not clear.
    """

    limit: float

    def __call__(self, rng: np.random.Generator) -> Outcome:
        planned = 2000
        half = round(self.limit * planned / 2)
        frame = _assign(half, half)
        frame["converted"] = rng.binomial(1, 0.10, 2 * half)
        frame["entered"] = np.tile(np.arange(half), 2)
        plan = _plan(planned, 0.0)

        def _at(share: float) -> dict[str, Any]:
            data = frame.loc[frame["entered"] < share * planned / 2].drop(columns="entered")
            return analyze_experiment(data, experiment=plan, results_seen=share >= 1)

        early = _at(0.95)["analysis"]["frequentist"]
        promising = early["p_value"] < 0.05
        return _outcome(_at(1.0 if promising else self.limit), 0.0)


# --- Registry -----------------------------------------------------------------------

ONE_LOOK = ("type_i", "coverage", "false_ship")
UNEQUAL_LIFT = Revenue(1800, 200, 0.10, 1.4, lift=0.20, mpe_share=0.20)

SCENARIOS: dict[str, Scenario] = {
    "aa_binary": Scenario(
        "A/A test, 10% baseline, 1,000 users per arm", Binary(1000, 1000, 0.10, 0.0, 0.0), 0.0,
        ONE_LOOK,
    ),
    "practical_threshold": Scenario(
        "True effect equal to the practical threshold (2 points), 2,000 per arm",
        Binary(2000, 2000, 0.10, 0.02, 0.02), 0.02, ("coverage", "false_ship"),
    ),
    "positive_effect": Scenario(
        "3-point effect on a 10% baseline, 1,772 per arm (planned power 80%)",
        Binary(1772, 1772, 0.10, 0.03, 0.0), 0.03, ("power", "coverage"),
        ship_is_false=False, power=power_binary(0.10, 0.13, 1772, 1772)["power"],
    ),
    "rare_events": Scenario(
        "A/A test, 0.2% baseline, 1,000 per arm", Binary(1000, 1000, 0.002, 0.0, 0.0), 0.0,
        ONE_LOOK,
    ),
    "small_samples": Scenario(
        "A/A test, 30% baseline, 15 users per arm", Binary(15, 15, 0.30, 0.0, 0.0), 0.0, ONE_LOOK,
    ),
    "unequal_allocation": Scenario(
        "A/A test, 5% baseline, 1,800 control and 200 treatment users",
        Binary(1800, 200, 0.05, 0.0, 0.0), 0.0, ONE_LOOK,
    ),
    "heavy_tailed_revenue": Scenario(
        "A/A revenue, 10% buyers, log-normal orders (sigma 1.4), 1,000 per arm",
        Revenue(1000, 1000, 0.10, 1.4), 0.0, ONE_LOOK,
    ),
    "zero_inflated_revenue": Scenario(
        "A/A revenue, 3% buyers, log-normal orders (sigma 0.8), 1,000 per arm",
        Revenue(1000, 1000, 0.03, 0.8), 0.0, ONE_LOOK,
    ),
    "unequal_revenue": Scenario(
        "A/A revenue, 10% buyers (sigma 1.4), 1,800 control and 200 treatment users",
        Revenue(1800, 200, 0.10, 1.4), 0.0, ONE_LOOK,
    ),
    "small_revenue": Scenario(
        "A/A revenue, all users buy (sigma 1.0), 40 per arm",
        Revenue(40, 40, 1.0, 1.0), 0.0, ONE_LOOK,
    ),
    "ratio_metric": Scenario(
        "A/A clicks per visit, 1,000 users per arm", ratio_metric, 0.0, ONE_LOOK
    ),
    "clustered": Scenario(
        "Null effect, 20 clusters per arm with 20 to 119 users", Clustered(20), 0.0, ONE_LOOK
    ),
    "few_clusters": Scenario(
        "Null effect, 10 clusters per arm, the smallest number that can SHIP",
        Clustered(10), 0.0, ONE_LOOK,
    ),
    "cluster_guardrail": Scenario(
        "Large benefit, 20 clusters per arm, guardrail exactly at its margin",
        Clustered(20, effect=0.25, margin=0.05), 0.25, ("false_ship_guardrail", "false_harm"),
    ),
    "multiple_guardrails": Scenario(
        "Large benefit, three guardrails, one exactly at its margin",
        Guardrails(), 0.12, ("false_ship_guardrail", "false_harm"),
    ),
    "many_arms": Scenario(
        "Three arms without any effect, 800 per arm", ManyArms(), 0.0,
        ("fwer", "coverage", "false_ship"),
    ),
    "missing_ci": Scenario(
        "Strong evidence with a missing or broken interval", MissingEvidence("ci"), 0.0,
        ("ship_without_evidence",), repetitions=5000,
    ),
    "missing_bayesian": Scenario(
        "Strong evidence, expected-loss limit, missing or broken Bayesian result",
        MissingEvidence("bayes"), 0.0, ("ship_without_evidence",), repetitions=5000,
    ),
    "sequential_null": Scenario(
        "Null effect, five planned looks, 2,000 per arm", Sequential(0.0, 0.0), 0.0, ONE_LOOK
    ),
    "sequential_threshold": Scenario(
        "True effect equal to the practical threshold, five planned looks",
        Sequential(0.03, 0.03), 0.03, ("coverage", "false_ship"),
    ),
    "sequential_guardrail": Scenario(
        "Large benefit, five planned looks, guardrail exactly at its margin",
        Sequential(0.10, 0.0, guardrail_at_margin=True), 0.10,
        ("false_ship_guardrail", "false_harm"),
    ),
    "outcome_dependent_looks": Scenario(
        "Null effect, no schedule: the analyst looks again soon after promising results",
        Sequential(0.0, 0.0, timing="chosen"), 0.0, ONE_LOOK,
    ),
    "extension_within_tolerance": Scenario(
        "Null effect, fixed horizon extended to 110% when interim results are not significant",
        ExtendedHorizon(1.10), 0.0, ONE_LOOK,
    ),
    "extension_beyond_plan": Scenario(
        "Null effect, fixed horizon extended to 150% when interim results are not significant",
        ExtendedHorizon(1.50), 0.0, ("false_ship",),
    ),
    # New scenarios go to the end: the position is part of the seed.
    "unequal_revenue_small_control": Scenario(
        "A/A revenue, 10% buyers (sigma 1.4), 200 control and 1,800 treatment users",
        Revenue(200, 1800, 0.10, 1.4), 0.0, ONE_LOOK,
    ),
    "unequal_revenue_threshold": Scenario(
        "True revenue lift of 20%, equal to the practical threshold, 1,800 and 200 users",
        UNEQUAL_LIFT, 0.20 * UNEQUAL_LIFT.mean, ("coverage", "false_ship"),
    ),
}  # fmt: skip

# With 10,000 repetitions the 99% interval of a 5% rate is +-0.6 points wide.
REPETITIONS = {"quick": 200, "full": 10_000}
# A scenario whose interval still contains the limit is repeated with more data once.
EXTENSION_FACTOR = 4
CHUNK = 100


def _run_chunk(name: str, seed: int, first: int, count: int) -> list[Outcome]:
    scenario = SCENARIOS[name]
    index = list(SCENARIOS).index(name)
    return [
        scenario.simulate(np.random.default_rng([seed, index, i]))
        for i in range(first, first + count)
    ]


def summarize(scenario: Scenario, outcomes: list[Outcome]) -> dict[str, Any]:
    """Rates, bias and the criteria of one scenario."""
    n = len(outcomes)
    labels = pd.Series([o.label for o in outcomes]).value_counts().to_dict()
    n_ship, n_harm = labels.get("SHIP", 0), labels.get("STOP_FOR_HARM", 0)
    rejected = [o.rejected for o in outcomes if o.rejected is not None]
    covered = [o.covered for o in outcomes if o.covered is not None]
    estimates = np.array([o.estimate for o in outcomes if o.estimate is not None])
    null = scenario.truth == 0

    checks: dict[str, dict[str, Any]] = {}
    for name in scenario.checks:
        if name in {"type_i", "fwer"}:
            checks[name] = check_rate(name, sum(rejected), len(rejected))
        elif name == "coverage":
            checks[name] = check_rate(name, sum(covered), len(covered))
        elif name == "power":
            assert scenario.power is not None
            checks[name] = check_power(sum(rejected), len(rejected), scenario.power)
        elif name == "false_harm":
            checks[name] = check_rate(name, n_harm, n)
        else:
            checks[name] = check_rate(name, n_ship, n)

    errors = estimates - scenario.truth
    return {
        "description": scenario.description,
        "n_sims": n,
        "truth": scenario.truth,
        "bias": float(errors.mean()) if errors.size else None,
        "bias_mc_se": float(errors.std(ddof=1) / np.sqrt(errors.size)) if errors.size > 1 else None,
        "rmse": float(np.sqrt(np.mean(errors**2))) if errors.size else None,
        "type_i_error": rate(sum(rejected), len(rejected)) if rejected and null else None,
        "power": rate(sum(rejected), len(rejected)) if rejected and not null else None,
        "coverage": rate(sum(covered), len(covered)) if covered else None,
        "false_ship": rate(n_ship, n) if scenario.ship_is_false else None,
        "false_stop_for_harm": rate(n_harm, n) if scenario.harm_is_false else None,
        "decisions": labels,
        "checks": checks,
        "status": overall_status(checks),
    }


def run_decision_suite(
    mode: str = "quick",
    seed: int = 42,
    workers: int = 1,
    scenarios: list[str] | None = None,
) -> dict[str, Any]:
    """Run the scenarios and compare them with the criteria fixed in ``criteria``."""
    if mode not in REPETITIONS:
        raise ValueError(f"mode must be one of {sorted(REPETITIONS)}")
    started = time.perf_counter()
    names = list(SCENARIOS) if scenarios is None else scenarios
    outcomes: dict[str, list[Outcome]] = {name: [] for name in names}

    def _extend(targets: dict[str, int]) -> None:
        jobs = [
            (name, seed, first, min(CHUNK, total - first))
            for name, total in targets.items()
            for first in range(len(outcomes[name]), total, CHUNK)
        ]
        if workers > 1:
            with ProcessPoolExecutor(workers) as pool:
                results = list(pool.map(_run_chunk, *zip(*jobs, strict=True)))
        else:
            results = [_run_chunk(*job) for job in jobs]
        for job, chunk in zip(jobs, results, strict=True):
            outcomes[job[0]].extend(chunk)

    def _repetitions(name: str) -> int:
        own = SCENARIOS[name].repetitions
        return REPETITIONS[mode] if own is None or mode == "quick" else own

    _extend({name: _repetitions(name) for name in names})
    results = {name: summarize(SCENARIOS[name], outcomes[name]) for name in names}
    if mode == "full":
        unclear = [n for n, r in results.items() if r["status"] == "INSUFFICIENT_PRECISION"]
        if unclear:
            _extend({name: EXTENSION_FACTOR * len(outcomes[name]) for name in unclear})
        for name in unclear:
            first = {k: c["status"] for k, c in results[name]["checks"].items()}
            results[name] = summarize(SCENARIOS[name], outcomes[name])
            results[name]["first_stage"] = first
    return {
        "engine_version": __version__,
        "mode": mode,
        "seed": seed,
        "criteria": {name: {"side": s, "limit": v} for name, (s, v) in LIMITS.items()},
        "mc_confidence": CONFIDENCE,
        "scenarios": results,
        "status_counts": pd.Series([r["status"] for r in results.values()])
        .value_counts()
        .to_dict(),
        "runtime_seconds": time.perf_counter() - started,
    }
