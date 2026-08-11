import pandas as pd
from earphone_wear.models import AnalysisSpec, RejectedMethod
from earphone_wear.statistics import adjust_pvalues, run_comparison


def make_spec(**overrides: object) -> AnalysisSpec:
    values: dict[str, object] = {
        "analysis_id": "advanced-analysis",
        "outcome": "value",
        "outcome_type": "continuous",
        "role": "primary",
        "design": "independent",
        "group_count": 3,
        "method": "welch_anova",
        "effect_size": "omega_squared",
        "confidence_level": 0.95,
        "multiplicity_strategy": "games_howell",
        "selection_rationale": "Multiple independent groups require an omnibus comparison.",
        "diagnostics_considered": ["sample_size", "variance", "outliers"],
        "rejected_alternatives": [
            RejectedMethod(method="kruskal_wallis", reason="Mean differences are the estimand.")
        ],
        "group_field": "group_id",
        "value_field": "value",
    }
    values.update(overrides)
    return AnalysisSpec.model_validate(values)


def test_holm_adjustment_is_monotone() -> None:
    adjusted = adjust_pvalues([0.01, 0.03, 0.20], method="holm")

    assert adjusted == sorted(adjusted)
    assert adjusted[0] >= 0.01
    assert adjusted == [0.03, 0.06, 0.2]


def test_welch_anova_produces_games_howell_post_hoc_rows() -> None:
    data = pd.DataFrame(
        {
            "group_id": ["a"] * 4 + ["b"] * 4 + ["c"] * 4,
            "value": [5, 6, 6, 7, 3, 4, 4, 5, 1, 2, 2, 3],
        }
    )

    result = run_comparison(make_spec(), data)

    assert result.status == "complete"
    assert result.method == "welch_anova"
    assert len(result.post_hoc) == 3
    assert {row.adjustment_method for row in result.post_hoc} == {"games_howell"}


def test_friedman_uses_only_complete_subject_blocks() -> None:
    data = pd.DataFrame(
        {
            "participant_id": ["p1"] * 3 + ["p2"] * 3 + ["p3"] * 2,
            "condition_id": ["a", "b", "c", "a", "b", "c", "a", "b"],
            "value": [5, 4, 3, 6, 3, 2, 4, 4],
        }
    )
    spec = make_spec(
        design="repeated_measures",
        method="friedman",
        effect_size="kendall_w",
        pairing_key="participant_id",
        group_field="condition_id",
    )

    result = run_comparison(spec, data)

    assert result.status == "complete"
    assert result.n_pairs == 2
    assert result.missing_handling == "complete_subject_blocks"


def test_kruskal_wallis_post_hoc_uses_holm_family_correction() -> None:
    data = pd.DataFrame(
        {
            "group_id": ["a"] * 4 + ["b"] * 4 + ["c"] * 4,
            "value": [1, 2, 2, 3, 2, 3, 4, 5, 6, 7, 7, 8],
        }
    )
    spec = make_spec(
        method="kruskal_wallis",
        effect_size="epsilon_squared",
        multiplicity_strategy="holm",
    )

    result = run_comparison(spec, data)

    assert result.status == "complete"
    assert len(result.post_hoc) == 3
    assert all(row.adjusted_p_value is not None for row in result.post_hoc)
    assert {row.adjustment_method for row in result.post_hoc} == {"holm"}


def test_mcnemar_uses_complete_paired_binary_rows() -> None:
    data = pd.DataFrame(
        {
            "participant_id": [f"p{index}" for index in range(1, 7) for _ in range(2)],
            "condition_id": ["a", "b"] * 6,
            "event": [0, 1, 0, 1, 1, 0, 0, 1, 1, 1, 0, 0],
        }
    )
    spec = make_spec(
        outcome="event",
        outcome_type="binary",
        design="paired",
        group_count=2,
        method="mcnemar",
        effect_size="paired_risk_difference_direction",
        pairing_key="participant_id",
        group_field="condition_id",
    )

    result = run_comparison(spec, data)

    assert result.status == "complete"
    assert result.n_pairs == 6
    assert result.p_value is not None


def test_censored_time_requires_event_status() -> None:
    plan = make_spec(
        outcome="duration",
        outcome_type="time_to_event",
        group_count=2,
        method="kaplan_meier_logrank",
        effect_size="hazard_ratio",
        duration_field="duration",
        event_status_field="event",
    )
    data_without_event_status = pd.DataFrame(
        {"group_id": ["a", "a", "b", "b"], "duration": [10, 12, 8, 11]}
    )

    result = run_comparison(plan, data_without_event_status)

    assert result.status == "blocked"
    assert result.reason_code == "EVENT_STATUS_MISSING"


def test_valid_censored_time_runs_logrank() -> None:
    plan = make_spec(
        outcome="duration",
        outcome_type="time_to_event",
        group_count=2,
        method="kaplan_meier_logrank",
        effect_size="hazard_ratio",
        duration_field="duration",
        event_status_field="event",
    )
    data = pd.DataFrame(
        {
            "group_id": ["a"] * 6 + ["b"] * 6,
            "duration": [4, 8, 12, 14, 18, 20, 3, 7, 10, 15, 17, 22],
            "event": [1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 1],
        }
    )

    result = run_comparison(plan, data)

    assert result.status == "complete"
    assert result.p_value is not None
    assert result.effect_size_name == "hazard_ratio"
