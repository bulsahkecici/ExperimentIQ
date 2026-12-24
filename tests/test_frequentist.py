import numpy as np
import pytest
from scipy.stats import ttest_ind

from experimentiq.exceptions import InsufficientDataError, ValidationError
from experimentiq.frequentist.bootstrap import bootstrap_ci
from experimentiq.frequentist.continuous import mann_whitney, permutation_test, welch_ttest
from experimentiq.frequentist.effect_size import cohens_d, hedges_g
from experimentiq.frequentist.equivalence import non_inferiority, tost_equivalence
from experimentiq.frequentist.proportions import chi_square_test, fisher_exact, two_proportion_ztest
from experimentiq.frequentist.ratio import delta_method_ratio


def test_ztest_detects_clear_lift():
    control = np.array([0] * 900 + [1] * 100)
    treatment = np.array([0] * 800 + [1] * 200)
    result = two_proportion_ztest(control, treatment)
    assert result.estimate == pytest.approx(0.10)
    assert result.p_value < 0.001
    assert result.ci.low > 0


def test_ztest_aa_not_automatically_significant():
    rng = np.random.default_rng(0)
    control = rng.binomial(1, 0.2, size=500)
    treatment = rng.binomial(1, 0.2, size=500)
    result = two_proportion_ztest(control, treatment)
    assert result.p_value > 0.001


def test_zero_conversion_and_all_converted():
    zeros = np.zeros(20)
    ones = np.ones(20)
    result = two_proportion_ztest(zeros, zeros)
    assert result.estimate == 0
    result_ones = two_proportion_ztest(ones, ones)
    assert result_ones.estimate == 0


def test_empty_and_invalid_binary():
    with pytest.raises(InsufficientDataError):
        two_proportion_ztest(np.array([]), np.array([1, 0]))
    with pytest.raises(ValidationError):
        two_proportion_ztest(np.array([0.2, 0.3]), np.array([0.1, 0.4]))


def test_fisher_and_chi_square_agree_on_direction():
    control = np.array([0] * 30 + [1] * 10)
    treatment = np.array([0] * 20 + [1] * 20)
    chi = chi_square_test(control, treatment)
    fisher = fisher_exact(control, treatment)
    assert chi.estimate > 0
    assert fisher.p_value < 0.05


def test_welch_matches_scipy():
    rng = np.random.default_rng(1)
    control = rng.normal(0, 1, size=80)
    treatment = rng.normal(0.4, 1.2, size=90)
    ours = welch_ttest(control, treatment)
    stat, p_value = ttest_ind(treatment, control, equal_var=False)
    assert ours.statistic == pytest.approx(stat)
    assert ours.p_value == pytest.approx(p_value)


def test_welch_tiny_sample_and_zero_variance():
    with pytest.raises(InsufficientDataError):
        welch_ttest(np.array([1.0]), np.array([2.0, 3.0]))
    result = welch_ttest(np.array([1.0, 1.0, 1.0]), np.array([1.0, 1.0, 1.0]))
    assert result.estimate == 0


def test_mann_whitney_warns_not_median_test():
    result = mann_whitney(np.array([1, 2, 3, 4]), np.array([2, 3, 4, 5]))
    assert "median" in result.warnings[0].lower()


def test_permutation_reproducible():
    control = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    treatment = np.array([2.0, 3.0, 4.0, 5.0, 6.0])
    a = permutation_test(control, treatment, n_permutations=200, seed=7)
    b = permutation_test(control, treatment, n_permutations=200, seed=7)
    assert a.p_value == b.p_value


def test_bootstrap_ci_covers_estimate():
    rng = np.random.default_rng(2)
    control = rng.normal(0, 1, 100)
    treatment = rng.normal(0.3, 1, 100)
    result = bootstrap_ci(control, treatment, n_boot=300, seed=2)
    assert result["ci"]["low"] < result["estimate"] < result["ci"]["high"]


def test_effect_sizes_and_equivalence():
    control = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    treatment = np.array([1.1, 2.1, 3.1, 4.1, 5.1])
    assert cohens_d(control, treatment) > 0
    assert abs(hedges_g(control, treatment)) < abs(cohens_d(control, treatment)) + 1e-9
    rng = np.random.default_rng(3)
    ni = non_inferiority(rng.normal(0, 1, 200), rng.normal(0.05, 1, 200), margin=0.5)
    assert ni.extras["non_inferior"] is True
    tost = tost_equivalence(control, treatment, margin=1.0)
    assert "equivalent" in tost.extras


def test_delta_method_ratio():
    result = delta_method_ratio(
        np.array([1.0, 2.0, 0.0, 1.0]),
        np.array([2.0, 2.0, 1.0, 1.0]),
        np.array([2.0, 2.0, 1.0, 1.0]),
        np.array([2.0, 2.0, 1.0, 1.0]),
    )
    assert result.extras["ratio_treatment"] > result.extras["ratio_control"]


def test_one_observation_bootstrap_still_runs():
    result = bootstrap_ci(np.array([1.0]), np.array([2.0]), n_boot=50, seed=1)
    assert result["estimate"] == 1.0
