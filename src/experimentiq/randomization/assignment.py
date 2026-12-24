"""Deterministic hash assignment and stratified randomization."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

from experimentiq.exceptions import ValidationError


def hash_assignment(
    unit_id: str,
    experiment_id: str,
    variants: Sequence[str],
    weights: Sequence[float] | None = None,
    salt: str = "experimentiq",
) -> str:
    """Map a unit to a variant with a stable SHA-256 hash.

    The same unit, experiment, salt, and allocation always produce the same
    assignment. This is the production assignment rule; it is not a substitute
    for checking realized sample ratios after the fact.
    """
    if not variants:
        raise ValidationError("variants must be non-empty")
    if weights is None:
        weights = [1.0 / len(variants)] * len(variants)
    if len(weights) != len(variants):
        raise ValidationError("weights must match variants")
    if any(w < 0 for w in weights) or sum(weights) <= 0:
        raise ValidationError("weights must be non-negative and sum to a positive value")
    normalized = np.asarray(weights, dtype=float)
    normalized = normalized / normalized.sum()
    digest = hashlib.sha256(f"{salt}:{experiment_id}:{unit_id}".encode()).hexdigest()
    bucket = int(digest[:16], 16) / float(16**16)
    cumulative = 0.0
    for variant, weight in zip(variants, normalized, strict=True):
        cumulative += float(weight)
        if bucket < cumulative:
            return variant
    return variants[-1]


def assign_units(
    unit_ids: Iterable[str],
    experiment_id: str,
    variants: Sequence[str],
    weights: Sequence[float] | None = None,
    strata: Mapping[str, str] | None = None,
    salt: str = "experimentiq",
) -> pd.DataFrame:
    """Hash-assign units and record their stratum.

    Hash assignment is independent per unit, so it is stable over time and
    needs no shared state, but it does **not** balance strata: within a small
    stratum the realized split can deviate noticeably from the plan. The
    stratum is recorded only for later balance checks and never changes a
    unit's variant. Use :func:`stratified_block_assignment` when the full list
    of units is known in advance and exact within-stratum balance is required.
    """
    rows: list[dict[str, Any]] = []
    for unit_id in unit_ids:
        stratum = None if strata is None else strata.get(str(unit_id))
        variant = hash_assignment(str(unit_id), experiment_id, variants, weights, salt=salt)
        rows.append({"unit_id": str(unit_id), "variant": variant, "stratum": stratum})
    frame = pd.DataFrame(rows)
    frame.attrs["salt"] = salt
    return frame


def _target_counts(n: int, weights: np.ndarray) -> np.ndarray:
    """Largest-remainder allocation of n units to arms in proportion to weights."""
    raw = weights * n
    counts = np.floor(raw).astype(int)
    remainder = n - counts.sum()
    if remainder:
        order = np.argsort(-(raw - counts), kind="stable")
        counts[order[:remainder]] += 1
    return np.asarray(counts, dtype=int)


def stratified_block_assignment(
    unit_ids: Iterable[str],
    strata: Mapping[str, str],
    variants: Sequence[str],
    weights: Sequence[float] | None = None,
    seed: int = 42,
) -> pd.DataFrame:
    """Stratified randomization with exact allocation inside every stratum.

    Within each stratum the arm sizes are fixed by largest-remainder rounding
    of ``weights * n_stratum`` and the arm labels are randomly permuted over
    the stratum's units. Every stratum therefore matches the planned split up
    to one unit per arm. The result is reproducible for a given ``seed`` and
    input order. Requires the complete unit list up front (e.g. a customer
    list for an e-mail test), unlike streaming hash assignment.
    """
    if not variants:
        raise ValidationError("variants must be non-empty")
    w = (
        np.full(len(variants), 1.0 / len(variants))
        if weights is None
        else np.asarray(weights, dtype=float)
    )
    if w.size != len(variants) or np.any(w < 0) or w.sum() <= 0:
        raise ValidationError("weights must be non-negative, match variants, and sum to > 0")
    w = w / w.sum()
    ids = [str(u) for u in unit_ids]
    missing = [u for u in ids if u not in strata]
    if missing:
        raise ValidationError(f"{len(missing)} units have no stratum, e.g. {missing[:3]}")
    rng = np.random.default_rng(seed)
    by_stratum: dict[str, list[str]] = {}
    for uid in ids:
        by_stratum.setdefault(str(strata[uid]), []).append(uid)
    rows: list[dict[str, Any]] = []
    for stratum in sorted(by_stratum):
        members = by_stratum[stratum]
        labels = np.repeat(np.asarray(variants, dtype=object), _target_counts(len(members), w))
        rng.shuffle(labels)
        rows.extend(
            {"unit_id": uid, "variant": str(label), "stratum": stratum}
            for uid, label in zip(members, labels, strict=True)
        )
    frame = pd.DataFrame(rows)
    frame.attrs["seed"] = seed
    return frame


def assignment_balance(
    assignments: pd.DataFrame, expected: Mapping[str, float]
) -> dict[str, float]:
    counts = assignments["variant"].value_counts(normalize=True).to_dict()
    return {variant: float(counts.get(variant, 0.0) - share) for variant, share in expected.items()}
