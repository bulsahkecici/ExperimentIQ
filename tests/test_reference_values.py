"""Independent reference checks: the engine against SciPy and statsmodels.

Each test computes the same quantity with a separate, widely used
implementation (or a closed form) and requires agreement. These are the
"is the formula right?" tests; the Monte Carlo validation checks error rates.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportions_ztest

from experimentiq.bayesian.binary import beta_binomial_ab
from experimentiq.bayesian.continuous import bayesian_bootstrap_means, revenue_model
from experimentiq.design.duration import estimate_duration
from experimentiq.design.power import power_binary, power_continuous
from experimentiq.design.sample_size import (
    mde_from_sample_size_binary,
    sample_size_binary,
    sample_size_continuous,
    sample_size_ratio,
)
from experimentiq.exceptions import ValidationError
from experimentiq.frequentist.bootstrap import bootstrap_ci, cluster_bootstrap_ci
from experimentiq.frequentist.continuous import mann_whitney, permutation_test, welch_ttest
from experimentiq.frequentist.effect_size import cohens_d, hedges_g, lift
from experimentiq.frequentist.proportions import (
    chi_square_test,
    fisher_exact,
    two_proportion_ztest_counts,
)
from experimentiq.frequentist.ratio import delta_method_ratio
from experimentiq.multiple_testing.corrections import benjamini_hochberg, bonferroni, holm
from experimentiq.randomization.srm import sample_ratio_mismatch
from experimentiq.variance_reduction.regression import regression_adjust, stratified_estimate

RNG = np.random.default_rng(20261222)


def test_two_proportion_ztest_matches_statsmodels():
    result = two_proportion_ztest_counts(646, 6670, 859, 6710)
    z, p = proportions_ztest([859, 646], [6710, 6670])
    assert result.statistic == pytest.approx(z, rel=1e-12)
    assert result.p_value == pytest.approx(p, rel=1e-9)


@pytest.mark.parametrize("alternative", ["greater", "less"])
def test_one_sided_ztest_matches_statsmodels(alternative):
    result = two_proportion_ztest_counts(100, 1000, 125, 1000, alternative=alternative)
    sm_alt = "larger" if alternative == "greater" else "smaller"
    _, p = proportions_ztest([125, 100], [1000, 1000], alternative=sm_alt)
    assert result.p_value == pytest.approx(p, rel=1e-9)


def test_chi_square_equals_squared_z_and_fisher_matches_scipy():
    c, t = RNG.binomial(1, 0.10, 3000), RNG.binomial(1, 0.12, 3000)
    chi = chi_square_test(c, t)
    z = two_proportion_ztest_counts(int(c.sum()), c.size, int(t.sum()), t.size)
    assert chi.statistic == pytest.approx(z.statistic**2, rel=1e-9)
    assert chi.p_value == pytest.approx(z.p_value, rel=1e-9)
    small_c, small_t = np.r_[np.ones(3), np.zeros(20)], np.r_[np.ones(9), np.zeros(14)]
    fisher = fisher_exact(small_c, small_t)
    assert fisher.p_value == pytest.approx(stats.fisher_exact([[3, 20], [9, 14]]).pvalue, rel=1e-12)


def test_welch_matches_scipy_including_interval():
    x, y = RNG.lognormal(0, 1, 500), RNG.lognormal(0.1, 1.2, 700)
    result = welch_ttest(x, y)
    ref = stats.ttest_ind(y, x, equal_var=False)
    ci = ref.confidence_interval(0.95)
    assert result.statistic == pytest.approx(ref.statistic, rel=1e-10)
    assert result.p_value == pytest.approx(ref.pvalue, rel=1e-9)
    assert (result.ci.low, result.ci.high) == pytest.approx((ci.low, ci.high), rel=1e-9)
    assert result.extras["cohens_d"] == pytest.approx(cohens_d(x, y))


def test_mann_whitney_and_permutation_against_scipy():
    x, y = RNG.normal(0, 1, 200), RNG.normal(0.3, 1, 220)
    mw = mann_whitney(x, y)
    assert mw.p_value == pytest.approx(
        stats.mannwhitneyu(y, x, method="asymptotic").pvalue, rel=1e-10
    )
    perm = permutation_test(x, y, n_permutations=4000, seed=3)
    welch_p = stats.ttest_ind(y, x, equal_var=False).pvalue
    assert perm.p_value == pytest.approx(welch_p, abs=0.01)
    one_sided = permutation_test(x, y, n_permutations=2000, alternative="greater")
    assert one_sided.p_value < perm.p_value


def test_effect_sizes_match_closed_forms():
    x, y = RNG.normal(0, 2, 50), RNG.normal(1, 2, 60)
    pooled = np.sqrt((49 * x.var(ddof=1) + 59 * y.var(ddof=1)) / 108)
    assert cohens_d(x, y) == pytest.approx((y.mean() - x.mean()) / pooled)
    assert hedges_g(x, y) == pytest.approx(cohens_d(x, y) * (1 - 3 / (4 * 110 - 9)))
    assert lift(0.1, 0.12) == pytest.approx({"absolute_lift": 0.02, "relative_lift": 0.2})
    assert lift(0.0, 0.1)["relative_lift"] is None
    assert np.isnan(cohens_d(np.array([1.0]), y))
    assert cohens_d(np.ones(5), np.ones(5)) == 0.0


def test_continuous_sample_size_matches_statsmodels():
    design = sample_size_continuous(10, 2, mde_absolute=0.2)
    n_arm = NormalIndPower().solve_power(effect_size=0.1, alpha=0.05, power=0.8, ratio=1)
    assert design["n_control"] == int(np.ceil(n_arm))
    relative = sample_size_continuous(10, 2, mde_relative=0.02)
    assert relative["n_control"] == design["n_control"]
    with pytest.raises(ValidationError):
        sample_size_continuous(0, 2, mde_relative=0.1)


def test_binary_sample_size_is_the_smallest_n_reaching_power():
    design = sample_size_binary(0.10, mde_absolute=0.02)
    reached = power_binary(0.10, 0.12, design["n_control"], design["n_treatment"])["power"]
    short = power_binary(0.10, 0.12, design["n_control"] - 2, design["n_treatment"] - 2)["power"]
    assert reached >= 0.8 > short
    mde = mde_from_sample_size_binary(0.10, design["n_control"], design["n_treatment"])
    assert mde == pytest.approx(0.02, rel=0.1)


def test_power_functions_against_closed_form():
    se = np.sqrt(4 / 500 + 4 / 500)
    expected = stats.norm.cdf(0.4 / se - 1.959964) + stats.norm.cdf(-0.4 / se - 1.959964)
    assert power_continuous(0.4, 2, 500, 500)["power"] == pytest.approx(expected, rel=1e-6)
    assert power_continuous(0.4, 2, 500, 500, alternative="greater")["power"] > expected
    assert power_continuous(0.4, 2, 500, 500, alternative="less")["power"] < 0.01
    assert power_binary(0.1, 0.12, 4000, 4000, alternative="less")["power"] < 0.01
    with pytest.raises(ValidationError):
        power_continuous(0.4, 2, 0, 500)


def test_ratio_sample_size_and_delta_method_se_against_bootstrap():
    design = sample_size_ratio(0.3, 3.0, 2.0, 5.0, 2.5, mde_absolute=0.02)
    assert design["metric_type"] == "ratio" and design["n_total"] > 0
    n = 4000
    den_c, den_t = RNG.poisson(5, n) + 1, RNG.poisson(5, n) + 1
    num_c, num_t = RNG.binomial(den_c, 0.30), RNG.binomial(den_t, 0.32)
    result = delta_method_ratio(num_c, den_c, num_t, den_t)
    boot = []
    for _ in range(1500):
        i, j = RNG.integers(0, n, n), RNG.integers(0, n, n)
        boot.append(num_t[j].sum() / den_t[j].sum() - num_c[i].sum() / den_c[i].sum())
    assert result.extras["se"] == pytest.approx(np.std(boot, ddof=1), rel=0.06)


def test_multiple_testing_matches_statsmodels():
    p = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205]
    for engine, method in [
        (bonferroni, "bonferroni"),
        (holm, "holm"),
        (benjamini_hochberg, "fdr_bh"),
    ]:
        reject, adjusted, _, _ = multipletests(p, alpha=0.05, method=method)
        rows = engine(p)["results"]
        assert [r["p_adjusted"] for r in rows] == pytest.approx(list(adjusted), rel=1e-12)
        assert [r["reject"] for r in rows] == list(reject)


def test_beta_binomial_probability_of_superiority_matches_integration():
    result = beta_binomial_ab(40, 400, 52, 400, n_draws=400_000)
    xs = np.linspace(0, 1, 200_001)
    exact = np.trapezoid(stats.beta.pdf(xs, 53, 349) * stats.beta.cdf(xs, 41, 361), xs)
    assert result["probability_of_superiority"] == pytest.approx(exact, abs=3e-3)
    lo, hi = result["credible_interval_control"]
    assert (lo, hi) == pytest.approx(tuple(stats.beta.ppf([0.025, 0.975], 41, 361)))


def test_bayesian_bootstrap_matches_normal_posterior_for_large_samples():
    x, y = RNG.normal(10, 2, 2000), RNG.normal(10.3, 2, 2000)
    result = bayesian_bootstrap_means(x, y, n_draws=3000, seed=1)
    se = np.sqrt(x.var() / 2000 + y.var() / 2000)
    low, high = result["credible_interval_lift"]
    assert (high - low) / (2 * 1.96) == pytest.approx(se, rel=0.08)
    assert result["posterior_mean_lift"] == pytest.approx(y.mean() - x.mean(), abs=0.01)
    revenue = revenue_model(np.r_[np.zeros(50), x[:50]], np.r_[np.zeros(40), y[:60]], n_draws=500)
    assert revenue["share_zero_control"] == pytest.approx(0.5)
    assert revenue["conditional_on_positive"] is not None


def test_bootstrap_intervals_cover_the_welch_interval():
    x, y = RNG.normal(0, 1, 800), RNG.normal(0.2, 1, 800)
    boot = bootstrap_ci(x, y, n_boot=2000, seed=4)
    welch = welch_ttest(x, y)
    assert boot["ci"]["low"] == pytest.approx(welch.ci.low, abs=0.02)
    assert boot["ci"]["high"] == pytest.approx(welch.ci.high, abs=0.02)
    median = bootstrap_ci(x, y, n_boot=300, statistic="median")
    assert median["estimate"] == pytest.approx(np.median(y) - np.median(x))
    frame = pd.DataFrame(
        {
            "cluster": np.repeat(np.arange(200), 5),
            "variant": np.repeat(np.where(np.arange(200) % 2 == 0, "control", "treatment"), 5),
            "y": RNG.normal(size=1000),
        }
    )
    clustered = cluster_bootstrap_ci(
        frame, "cluster", "variant", "y", "control", "treatment", n_boot=200
    )
    assert clustered["n_clusters"] == 200 and clustered["ci"]["low"] < clustered["estimate"]


def test_srm_matches_scipy_and_warns_on_small_counts():
    result = sample_ratio_mismatch(
        {"control": 5100, "treatment": 4900}, {"control": 0.5, "treatment": 0.5}
    )
    assert result["p_value"] == pytest.approx(stats.chisquare([5100, 4900]).pvalue, rel=1e-12)
    seq = sample_ratio_mismatch([3, 4], [0.5, 0.5])
    assert seq["warning"] is not None and seq["labels"] == ["0", "1"]
    with pytest.raises(ValidationError):
        sample_ratio_mismatch([10], [1.0])
    with pytest.raises(ValidationError):
        sample_ratio_mismatch([0, 0], [0.5, 0.5])


def test_regression_adjustment_matches_ols_and_stratification():
    n = 2000
    variant = np.where(RNG.random(n) < 0.5, "treatment", "control")
    x = RNG.normal(size=n)
    y = 2 * x + 0.5 * (variant == "treatment") + RNG.normal(size=n)
    frame = pd.DataFrame(
        {"variant": variant, "x": x, "y": y, "stratum": np.where(x > 0, "hi", "lo")}
    )
    design = np.column_stack([np.ones(n), variant == "treatment", x])
    beta = np.linalg.lstsq(design, y, rcond=None)[0]
    assert regression_adjust(frame, "y", ["x"])["estimate"] == pytest.approx(beta[1], rel=1e-9)
    with pytest.raises(ValidationError):
        regression_adjust(frame, "y; import os", [])
    with pytest.raises(ValidationError):
        regression_adjust(frame, "y", ["post_x"])
    strat = stratified_estimate(frame, "y", "stratum")
    assert len(strat["strata"]) == 2 and strat["n"] == n


def test_duration_rounds_to_full_weeks():
    duration = estimate_duration(10_000, daily_traffic=1000)
    assert duration["planned_days"] == 14
    assert estimate_duration(100, 1000)["planned_days"] == 7
    assert estimate_duration(10_000, 1000, weekly_cycle=False)["planned_days"] == 10
    for bad in [(0, 10), (10, 0)]:
        with pytest.raises(ValidationError):
            estimate_duration(*bad)
    with pytest.raises(ValidationError):
        estimate_duration(10, 10, traffic_fraction=1.5)
