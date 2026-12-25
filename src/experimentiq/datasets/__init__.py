"""Adapters that convert public experiment datasets to the canonical schema."""

from experimentiq.datasets.hillstrom import prepare_hillstrom
from experimentiq.datasets.online_retail import assign_arms, customer_outcomes, load_transactions
from experimentiq.datasets.upworthy import audit_upworthy, load_packages, prepare_upworthy

__all__ = [
    "assign_arms",
    "audit_upworthy",
    "customer_outcomes",
    "load_packages",
    "load_transactions",
    "prepare_hillstrom",
    "prepare_upworthy",
]
