"""Online Retail II: two years of invoices from a UK gift wholesaler.

This is a sales ledger, not an experiment. Nobody was assigned to anything, so the
file cannot answer "did the change work?". It is used here for its customers: real
spending is mostly zeros with a few very large buyers, which is much harder on a
t-test than the synthetic data in :mod:`experimentiq.simulation`.

:func:`customer_outcomes` builds one row per customer with

- ``pre_experiment_revenue``: net spend from 2009-12-01 to 2010-11-30, and
- ``revenue`` and ``purchased``: net spend, and any order, in the following quarter.

:func:`assign_arms` then splits those customers at random. With ``lift=0`` this is an
A/A test. With a positive ``lift`` the revenue of the treatment arm is multiplied by
``1 + lift``, so the true effect is known. That effect is simulated.

Reference: Chen, D. (2012). Online Retail II. UCI Machine Learning Repository.
DOI: 10.24432/C5CG6D
"""

from __future__ import annotations

import zipfile
from collections.abc import Mapping
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd

from experimentiq.exceptions import ValidationError

EXPECTED_COLUMNS = {"Invoice", "Quantity", "InvoiceDate", "Price", "Customer ID"}
PERIOD_START = pd.Timestamp("2010-12-01")
PERIOD_END = pd.Timestamp("2011-03-01")  # exclusive


def load_transactions(raw: Mapping[str, pd.DataFrame] | str | Path) -> pd.DataFrame:
    """Invoice lines of both yearly sheets, without the days they share.

    The first sheet runs to 2010-12-09 and the second starts on 2010-12-01, so the
    first nine days of December 2010 appear twice in the workbook.
    """
    if isinstance(raw, str | Path):
        path = Path(raw)
        source: Path | BytesIO = path
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                source = BytesIO(archive.read("online_retail_II.xlsx"))
        sheets: Mapping[str, pd.DataFrame] = pd.read_excel(
            source, sheet_name=None, engine="calamine"
        )
    else:
        sheets = raw
    parts: list[pd.DataFrame] = []
    for name, sheet in sheets.items():
        missing = EXPECTED_COLUMNS - set(sheet.columns)
        if missing:
            raise ValidationError(f"sheet '{name}' is missing columns: {sorted(missing)}")
        part = sheet[sorted(EXPECTED_COLUMNS)].copy()
        part["InvoiceDate"] = pd.to_datetime(part["InvoiceDate"])
        parts.append(part)
    parts.sort(key=lambda part: part["InvoiceDate"].min())
    for i in range(len(parts) - 1):
        parts[i] = parts[i].loc[parts[i]["InvoiceDate"] < parts[i + 1]["InvoiceDate"].min()]
    return pd.concat(parts, ignore_index=True)


def customer_outcomes(transactions: pd.DataFrame) -> pd.DataFrame:
    """One row per customer who bought something before the experiment period.

    Eligibility uses only the earlier year, so it cannot depend on the outcome.
    Customers who did not come back keep a revenue of 0. Cancellations are negative
    lines and are subtracted; lines without a customer ID are dropped.
    """
    lines = transactions.dropna(subset=["Customer ID"])
    lines = lines.assign(
        user_id="c" + lines["Customer ID"].astype(int).astype(str),
        amount=(lines["Quantity"] * lines["Price"]).astype(float),
    )
    before = lines.loc[lines["InvoiceDate"] < PERIOD_START]
    during = lines.loc[(lines["InvoiceDate"] >= PERIOD_START) & (lines["InvoiceDate"] < PERIOD_END)]
    eligible = pd.Index(sorted(before.loc[before["Quantity"] > 0, "user_id"].unique()))
    buyers = set(during.loc[during["Quantity"] > 0, "user_id"])
    return pd.DataFrame(
        {
            "user_id": eligible,
            "purchased": [int(u in buyers) for u in eligible],
            "revenue": during.groupby("user_id")["amount"].sum().reindex(eligible).fillna(0.0),
            "pre_experiment_revenue": before.groupby("user_id")["amount"].sum().reindex(eligible),
        }
    ).reset_index(drop=True)


def assign_arms(customers: pd.DataFrame, *, seed: int, lift: float = 0.0) -> pd.DataFrame:
    """Split customers 50/50 at random and add a simulated revenue lift."""
    if lift < 0:
        raise ValidationError("lift must be zero or positive")
    treated = np.zeros(len(customers), dtype=bool)
    treated[: len(customers) // 2] = True
    np.random.default_rng(seed).shuffle(treated)
    out = customers.copy()
    out.insert(1, "variant", np.where(treated, "treatment", "control"))
    out["revenue"] = out["revenue"] * np.where(treated, 1 + lift, 1.0)
    return out
