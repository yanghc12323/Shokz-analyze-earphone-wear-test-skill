import numpy as np
import pytest
from earphone_wear.statistics import (
    mann_whitney_two_group,
    paired_two_group,
    welch_two_group,
    wilcoxon_two_group,
)
from scipy import stats


def test_welch_result_matches_scipy() -> None:
    group_a = np.array([5.0, 6.0, 7.0])
    group_b = np.array([2.0, 3.0, 4.0])

    result = welch_two_group(group_a, group_b, confidence=0.95)
    scipy_result = stats.ttest_ind(group_a, group_b, equal_var=False)

    assert result.n_a == 3 and result.n_b == 3
    assert result.estimate == pytest.approx(3.0)
    assert result.statistic == pytest.approx(float(scipy_result.statistic))
    assert result.p_value == pytest.approx(float(scipy_result.pvalue))
    assert result.p_value < 0.03
    assert result.effect_size_name == "hedges_g"
    assert result.ci_lower < result.estimate < result.ci_upper


def test_paired_analysis_drops_incomplete_pairs_as_pairs() -> None:
    result = paired_two_group([5.0, 6.0, None], [4.0, 2.0, 3.0], confidence=0.95)

    assert result.n_pairs == 2
    assert result.analyzed_ids == ["0", "1"]
    assert result.missing_handling == "complete_pairs"


def test_mann_whitney_reports_probability_and_rank_effect() -> None:
    result = mann_whitney_two_group([5, 6, 7], [1, 2, 3], confidence=0.95)

    assert result.effect_size_name == "rank_biserial"
    assert result.effect_size == pytest.approx(1.0)
    assert result.auxiliary_effects["probability_of_superiority"] == pytest.approx(1.0)


def test_seeded_rank_intervals_are_byte_identical() -> None:
    first = wilcoxon_two_group([4, 5, 5, 7], [2, 3, 4, 4], confidence=0.95, seed=42)
    second = wilcoxon_two_group([4, 5, 5, 7], [2, 3, 4, 4], confidence=0.95, seed=42)

    assert first.model_dump_json() == second.model_dump_json()
