"""Upworthy and Online Retail II adapters, on small frames in the original layouts."""

import json
import sys
import zipfile

import numpy as np
import pandas as pd
import pytest

from experimentiq import cli
from experimentiq.datasets.case_studies import online_retail_case_study, upworthy_case_study
from experimentiq.datasets.online_retail import assign_arms, customer_outcomes, load_transactions
from experimentiq.datasets.upworthy import (
    audit_upworthy,
    identical_pairs,
    load_packages,
    prepare_upworthy,
)
from experimentiq.exceptions import ValidationError
from experimentiq.pipeline import analyze_experiment


def _packages(test_id, day, viewers, clicks, headlines=None, images=None):
    n = len(viewers)
    return pd.DataFrame(
        {
            "created_at": [f"{day} 10:00:{i:02d}" + (".125" if i % 2 else "") for i in range(n)],
            "clickability_test_id": test_id,
            "headline": headlines or [f"{test_id} headline {i}" for i in range(n)],
            "eyecatcher_id": images or ["image"] * n,
            "impressions": viewers,
            "clicks": clicks,
        }
    )


@pytest.fixture
def archive():
    return pd.concat(
        [
            _packages("early", "2013-03-01", [1000, 1010], [20, 22]),
            _packages("broken", "2013-10-01", [4000, 3000, 3500], [40, 90, 35]),
            _packages("clear", "2014-09-01", [3000, 3020, 2990], [30, 32, 90]),
            _packages("flat", "2014-10-01", [2000, 2010], [30, 31], headlines=["same", "same"]),
        ],
        ignore_index=True,
    )


@pytest.fixture
def archive_csv(archive, tmp_path):
    path = tmp_path / "packages.csv"
    archive.to_csv(path)
    return path


# Upworthy


def test_packages_are_labelled_in_creation_order(archive, archive_csv):
    shuffled = load_packages(archive.sample(frac=1, random_state=0))
    clear = shuffled.loc[shuffled["clickability_test_id"] == "clear"]
    assert list(clear["variant"]) == ["package_1", "package_2", "package_3"]
    assert list(clear["impressions"]) == [3000, 3020, 2990]
    # The archive mixes timestamps with and without fractions of a second.
    assert load_packages(archive_csv)["created_at"].notna().all()


def test_audit_flags_the_broken_split_and_finds_the_real_difference(archive):
    audit = audit_upworthy(load_packages(archive)).set_index("test_id")
    assert audit["srm_detected"].to_dict() == {
        "broken": True,
        "clear": False,
        "early": False,
        "flat": False,
    }
    assert audit["any_difference"].to_dict() == {
        "broken": True,
        "clear": True,
        "early": False,
        "flat": False,
    }
    assert audit.loc["clear", "viewers"] == 9010
    assert not audit.loc["flat", "distinct_headlines"]


@pytest.mark.parametrize(
    ("day", "period"),
    [
        ("2013-06-24", "before"),
        ("2013-06-25", "reported_problem"),
        ("2014-01-10", "reported_problem"),
        ("2014-01-11", "after"),
    ],
)
def test_reported_problem_period_includes_both_end_dates(day, period):
    audit = audit_upworthy(load_packages(_packages("t", day, [100, 100], [5, 5])))
    assert audit["period"].tolist() == [period]


def test_audit_skips_tests_with_one_package():
    lonely = _packages("solo", "2014-05-01", [500], [5])
    assert audit_upworthy(load_packages(lonely)).empty


def test_expanded_test_keeps_the_published_totals(archive):
    frame = prepare_upworthy(load_packages(archive), "clear")
    assert frame["user_id"].is_unique
    totals = frame.groupby("variant")["clicked"].agg(["size", "sum"])
    assert totals["size"].tolist() == [3000, 3020, 2990]
    assert totals["sum"].tolist() == [30, 32, 90]


def test_expanded_test_agrees_with_the_audit_in_the_pipeline(archive):
    plan = {
        "primary_metric": "clicked",
        "control_label": "package_1",
        "treatment_labels": ["package_2", "package_3"],
    }
    packages = load_packages(archive)
    clear = analyze_experiment(prepare_upworthy(packages, "clear"), experiment=plan)
    rejected = {r["label"]: r["reject"] for r in clear["analysis"]["multiple_testing"]["results"]}
    assert rejected == {"package_2": False, "package_3": True}

    broken = analyze_experiment(prepare_upworthy(packages, "broken"), experiment=plan)
    assert broken["decision"]["label"] == "INVALID_EXPERIMENT"
    assert "sample_ratio_mismatch" in broken["decision"]["reason_codes"]


def test_identical_pairs_leave_out_the_problem_period(archive):
    same = _packages("dup", "2013-11-01", [1000, 1000], [10, 60], headlines=["x", "x"])
    packages = load_packages(pd.concat([archive, same], ignore_index=True))
    assert identical_pairs(packages) == {"pairs": 1, "alpha": 0.05, "share_significant": 0.0}
    only_problem_period = identical_pairs(load_packages(same))
    assert only_problem_period["pairs"] == 0
    assert only_problem_period["share_significant"] is None


def test_upworthy_rejects_bad_input(archive):
    with pytest.raises(ValidationError, match="missing columns"):
        load_packages(archive.drop(columns="clicks"))
    with pytest.raises(ValidationError, match="more clicks than viewers"):
        load_packages(archive.assign(clicks=archive["impressions"] + 1))
    with pytest.raises(ValidationError, match="not in the file"):
        prepare_upworthy(load_packages(archive), "unknown")


def test_upworthy_case_study(archive):
    study = upworthy_case_study(archive)
    assert (study["tests"], study["packages"]) == (4, 10)
    assert study["srm_by_period"]["reported_problem"]["srm_detected"]["share"] == 1.0
    assert study["srm_by_period"]["after"]["srm_detected"]["count"] == 0
    # "flat" repeats a headline, so it cannot be the headline-only example.
    examples = study["examples"]
    assert examples["largest_headline_only_test"]["test_id"] == "clear"
    assert examples["largest_test_in_problem_period"]["decision"] == "INVALID_EXPERIMENT"


def test_upworthy_case_study_needs_every_period(archive):
    recent = archive.loc[archive["clickability_test_id"].isin(["clear", "flat"])]
    with pytest.raises(ValidationError, match="no tests from the period 'before'"):
        upworthy_case_study(recent)
    repeated_only = archive.loc[archive["clickability_test_id"] != "clear"]
    with pytest.raises(ValidationError, match="headline-only"):
        upworthy_case_study(repeated_only)


# Online Retail II

COLUMNS = ["Invoice", "Quantity", "InvoiceDate", "Price", "Customer ID"]


def _sheet(*rows):
    return pd.DataFrame(rows, columns=COLUMNS)


@pytest.fixture
def workbook():
    shared = ("3", 4, "2010-12-03 09:00", 5.0, 1.0)
    return {
        "Year 2009-2010": _sheet(
            ("1", 10, "2010-01-05 09:00", 2.0, 1.0),
            ("2", 1, "2010-02-05 09:00", 30.0, 2.0),
            ("C2", -1, "2010-02-06 09:00", 30.0, 2.0),
            ("2b", 3, "2010-03-01 09:00", 1.0, None),
            ("C9", -2, "2010-04-01 09:00", 7.0, 4.0),
            shared,
        ),
        "Year 2010-2011": _sheet(
            ("2c", 1, "2010-12-01 08:00", 1.0, 3.0),
            shared,
            ("C3", -1, "2011-01-10 09:00", 5.0, 1.0),
            ("4", 9, "2011-03-01 00:00", 5.0, 2.0),
        ),
    }


def _ledger(n, seed=0):
    """A workbook with ``n`` customers whose spend is correlated across the years."""
    rng = np.random.default_rng(seed)
    before = rng.lognormal(4, 1, n)
    during = np.where(rng.random(n) < 0.5, before * rng.lognormal(-1, 0.3, n), 0.0)
    ids = np.arange(1, n + 1, dtype=float)
    return {
        "a": pd.DataFrame(
            {
                "Invoice": "1",
                "Quantity": 1,
                "InvoiceDate": "2010-06-01",
                "Price": before,
                "Customer ID": ids,
            }
        ),
        "b": pd.DataFrame(
            {
                "Invoice": "2",
                "Quantity": 1,
                "InvoiceDate": "2010-12-15",
                "Price": during,
                "Customer ID": ids,
            }
        ),
    }


def test_shared_days_are_counted_once(workbook):
    lines = load_transactions(workbook)
    assert len(lines) == 9
    assert (lines["Invoice"] == "3").sum() == 1
    # The order of the sheets does not matter.
    reversed_sheets = dict(reversed(list(workbook.items())))
    pd.testing.assert_frame_equal(load_transactions(reversed_sheets), lines)


def test_customer_outcomes(workbook):
    customers = customer_outcomes(load_transactions(workbook)).set_index("user_id")
    # Customer 3 is new in December and customer 4 only has a cancellation.
    assert list(customers.index) == ["c1", "c2"]
    # Four items at 5.00, one of them returned.
    assert customers.loc["c1", ["purchased", "revenue"]].tolist() == [1, 15.0]
    # The order on 2011-03-01 falls after the experiment period.
    assert customers.loc["c2", ["purchased", "revenue"]].tolist() == [0, 0.0]
    assert customers["pre_experiment_revenue"].tolist() == [20.0, 0.0]


def test_assign_arms_is_balanced_reproducible_and_applies_the_lift():
    customers = customer_outcomes(load_transactions(_ledger(201)))
    plain = assign_arms(customers, seed=7)
    lifted = assign_arms(customers, seed=7, lift=0.2)
    assert plain["variant"].value_counts().to_dict() == {"control": 101, "treatment": 100}
    pd.testing.assert_series_equal(plain["variant"], lifted["variant"])
    assert not plain["variant"].equals(assign_arms(customers, seed=8)["variant"])

    factor = np.where(plain["variant"] == "treatment", 1.2, 1.0)
    np.testing.assert_allclose(lifted["revenue"], plain["revenue"] * factor)
    pd.testing.assert_series_equal(
        lifted["pre_experiment_revenue"], customers["pre_experiment_revenue"]
    )
    with pytest.raises(ValidationError):
        assign_arms(customers, seed=7, lift=-0.1)


def test_online_retail_case_study_recovers_the_simulated_lift():
    study = online_retail_case_study(_ledger(400), n_splits=300, lift=0.2)
    null, lifted = study["no_effect"], study["simulated_lift"]
    assert null["true_effect"] == 0
    # 300 splits put the standard error of a 5% rate at 1.3 points.
    for method in ("welch", "cuped"):
        assert null[method]["significant"]["share"] < 0.10
        assert lifted[method]["coverage"]["share"] > 0.90
        assert lifted[method]["mean_estimate"] == pytest.approx(lifted["true_effect"], rel=0.15)
    assert lifted["cuped"]["median_interval_width"] < lifted["welch"]["median_interval_width"]


def test_missing_retail_columns_are_named(workbook):
    workbook["Year 2010-2011"] = workbook["Year 2010-2011"].drop(columns="Price")
    with pytest.raises(ValidationError, match="Year 2010-2011.*Price"):
        load_transactions(workbook)


def _write_workbook(path, sheets):
    """A minimal .xlsx with inline strings, zipped like the UCI download."""
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"

    def cell(value):
        if value is None or value != value:
            return "<c/>"
        if isinstance(value, str):
            return f'<c t="inlineStr"><is><t>{value}</t></is></c>'
        return f"<c><v>{value}</v></c>"

    xlsx = path.with_name("inner.xlsx")
    with zipfile.ZipFile(xlsx, "w") as z:
        z.writestr("[Content_Types].xml", f'<Types xmlns="{package}/content-types"/>')
        z.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{package}/relationships"><Relationship Id="r0" '
            f'Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        names, links = "", ""
        for i, (name, frame) in enumerate(sheets.items(), start=1):
            rows = [list(frame.columns), *frame.astype(object).to_numpy().tolist()]
            body = "".join(f"<row>{''.join(cell(v) for v in row)}</row>" for row in rows)
            z.writestr(
                f"xl/worksheets/sheet{i}.xml",
                f'<worksheet xmlns="{main}"><sheetData>{body}</sheetData></worksheet>',
            )
            names += f'<sheet name="{name}" sheetId="{i}" r:id="r{i}"/>'
            links += (
                f'<Relationship Id="r{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>'
            )
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>{names}</sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{package}/relationships">{links}</Relationships>',
        )
    with zipfile.ZipFile(path, "w") as z:
        z.write(xlsx, "online_retail_II.xlsx")


# Commands


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["experimentiq", *map(str, args)])
    cli.main()


def test_upworthy_commands(archive_csv, tmp_path, monkeypatch):
    out = tmp_path / "viewers.csv"
    _run(
        monkeypatch,
        *("prepare-upworthy", "--raw", archive_csv, "--test-id", "clear", "--out", out),
    )
    assert len(pd.read_csv(out)) == 9010

    report = tmp_path / "upworthy.json"
    _run(monkeypatch, "case-study", "upworthy", "--raw", archive_csv, "--out", report)
    assert json.loads(report.read_text())["tests"] == 4


def test_online_retail_commands_read_the_zipped_workbook(workbook, tmp_path, monkeypatch):
    pytest.importorskip("python_calamine")
    raw = tmp_path / "online_retail_II.zip"
    _write_workbook(raw, workbook)
    pd.testing.assert_frame_equal(
        customer_outcomes(load_transactions(raw)), customer_outcomes(load_transactions(workbook))
    )

    out = tmp_path / "split.csv"
    _run(monkeypatch, "prepare-online-retail", "--raw", raw, "--lift", "0.2", "--out", out)
    assert set(pd.read_csv(out)["variant"]) == {"control", "treatment"}

    monkeypatch.setattr(cli, "online_retail_case_study", lambda path: {"raw": str(path)})
    report = tmp_path / "online_retail.json"
    _run(monkeypatch, "case-study", "online-retail", "--raw", raw, "--out", report)
    assert json.loads(report.read_text()) == {"raw": str(raw)}
