"""Dataset adapters. Uses a small synthetic frame in the Hillstrom layout."""

import pandas as pd
import pytest

from experimentiq.data_quality.schema import apply_mapping, infer_mapping
from experimentiq.datasets.hillstrom import prepare_hillstrom
from experimentiq.exceptions import ValidationError


def _hillstrom_like(n: int = 30) -> pd.DataFrame:
    arms = ["No E-Mail", "Womens E-Mail", "Mens E-Mail"]
    return pd.DataFrame(
        {
            "recency": [i % 12 + 1 for i in range(n)],
            "history_segment": ["1) $0 - $100"] * n,
            "history": [float(10 + i) for i in range(n)],
            "mens": [i % 2 for i in range(n)],
            "womens": [(i + 1) % 2 for i in range(n)],
            "zip_code": ["Urban"] * n,
            "newbie": [0] * n,
            "channel": ["Web"] * n,
            "segment": [arms[i % 3] for i in range(n)],
            "visit": [i % 4 == 0 for i in range(n)],
            "conversion": [int(i % 7 == 0) for i in range(n)],
            "spend": [10.0 if i % 7 == 0 else 0.0 for i in range(n)],
        }
    )


def test_prepare_hillstrom_two_arm_canonical_frame():
    out = prepare_hillstrom(_hillstrom_like(), treatment_arm="mens")
    assert set(out["variant"]) == {"control", "treatment"}
    assert len(out) == 20
    assert out["user_id"].is_unique
    mapping = infer_mapping(list(out.columns))
    assert mapping["pre_experiment_revenue"] == "pre_experiment_revenue"
    assert mapping["pre_experiment_sessions"] is None  # recency is not a session count
    apply_mapping(out, {k: v for k, v in mapping.items() if v})


def test_prepare_hillstrom_three_arm_frame():
    out = prepare_hillstrom(_hillstrom_like(), treatment_arm="all")
    assert set(out["variant"]) == {"control", "womens", "mens"}
    assert len(out) == 30
    assert set(out["experiment_id"]) == {"hillstrom_abn"}


def test_prepare_hillstrom_rejects_other_files():
    with pytest.raises(ValidationError):
        prepare_hillstrom(pd.DataFrame({"a": [1]}))
    with pytest.raises(ValidationError):
        prepare_hillstrom(_hillstrom_like(), treatment_arm="kids")


def test_cli_commands_write_their_outputs(tmp_path, monkeypatch, capsys):
    """The CLI entry points used in the README and Makefile."""
    import json
    import sys

    from experimentiq import cli

    raw = tmp_path / "hillstrom.csv"
    _hillstrom_like(60).to_csv(raw, index=False)
    out = tmp_path / "processed.csv"
    monkeypatch.setattr(
        sys, "argv", ["experimentiq", "prepare-hillstrom", "--raw", str(raw), "--out", str(out)]
    )
    cli.main()
    assert len(pd.read_csv(out)) == 40

    demo = tmp_path / "demo.csv"
    monkeypatch.setattr(
        sys, "argv", ["experimentiq", "demo-data", "--out", str(demo), "--n", "500"]
    )
    cli.main()
    assert len(pd.read_csv(demo)) == 500

    monkeypatch.setattr(
        sys, "argv", ["experimentiq", "sample-size", "--baseline", "0.1", "--mde", "0.015"]
    )
    capsys.readouterr()
    cli.main()
    assert json.loads(capsys.readouterr().out)["n_total"] == 13380
