from dataclasses import replace

import pytest
from earphone_wear.ingest import CanonicalData
from earphone_wear.models import AnalysisPlan, AnalysisSpec, RejectedMethod, ResolvedRequest
from earphone_wear.plan import PlanContext, validate_analysis_plan
from earphone_wear.quality import GateDecision


def analysis_spec(**overrides: object) -> AnalysisSpec:
    values: dict[str, object] = {
        "analysis_id": "comfort_candidate_vs_reference",
        "outcome": "overall_comfort",
        "outcome_type": "continuous",
        "role": "primary",
        "design": "independent",
        "group_count": 2,
        "method": "welch_t",
        "effect_size": "hedges_g",
        "confidence_level": 0.95,
        "multiplicity_strategy": "none_single_comparison",
        "selection_rationale": (
            "The score is approximately continuous; Welch inference is robust to unequal variance."
        ),
        "diagnostics_considered": ["scale_properties", "sample_size", "outliers"],
        "rejected_alternatives": [
            RejectedMethod(
                method="mann_whitney",
                reason="The estimand is a mean difference and no severe rank-method trigger was found.",
            )
        ],
    }
    values.update(overrides)
    return AnalysisSpec.model_validate(values)


@pytest.fixture
def context(valid_data: CanonicalData) -> PlanContext:
    request = ResolvedRequest(study_id="quality-test")
    gate = GateDecision(
        run_blocked=False,
        scope_status={"quantitative": "ready", "photo": "not_requested"},
    )
    return PlanContext(request=request, data=valid_data, gate=gate)


def test_paired_method_requires_pairing_key(context: PlanContext) -> None:
    paired_request = context.request.model_copy(
        update={"analysis_design": "paired", "pairing_key": "participant_id"}
    )
    paired_context = replace(context, request=paired_request)
    plan = AnalysisPlan(
        study_id="quality-test",
        analyses=[
            analysis_spec(
                design="paired",
                method="paired_t",
                effect_size="standardized_mean_change",
                pairing_key=None,
            )
        ],
    )

    with pytest.raises(ValueError, match="pairing_key"):
        validate_analysis_plan(plan, paired_context)


def test_inference_requires_effect_size_and_ci(context: PlanContext) -> None:
    plan = AnalysisPlan(
        study_id="quality-test",
        analyses=[analysis_spec(effect_size=None, confidence_level=None)],
    )

    with pytest.raises(ValueError, match="effect_size"):
        validate_analysis_plan(plan, context)


@pytest.mark.parametrize(
    ("spec", "request_updates"),
    [
        (analysis_spec(), {}),
        (
            analysis_spec(
                design="paired",
                method="wilcoxon",
                effect_size="rank_biserial",
                pairing_key="participant_id",
            ),
            {"analysis_design": "paired", "pairing_key": "participant_id"},
        ),
        (
            analysis_spec(
                group_count=3,
                method="welch_anova",
                effect_size="omega_squared",
                multiplicity_strategy="games_howell_holm",
            ),
            {},
        ),
        (
            analysis_spec(
                design="repeated_measures",
                group_count=3,
                method="mixed_effects",
                effect_size="standardized_fixed_effect",
                pairing_key="participant_id",
            ),
            {"analysis_design": "repeated_measures", "pairing_key": "participant_id"},
        ),
        (
            analysis_spec(
                outcome="discomfort_occurred",
                outcome_type="binary",
                method="fisher_exact",
                effect_size="odds_ratio",
            ),
            {},
        ),
        (
            analysis_spec(
                outcome="discomfort_onset_min",
                outcome_type="time_to_event",
                method="kaplan_meier_logrank",
                effect_size="hazard_ratio",
                duration_field="wear_duration_min",
                event_status_field="discomfort_occurred",
            ),
            {},
        ),
    ],
)
def test_supported_statistical_plans_are_accepted(
    spec: AnalysisSpec, request_updates: dict[str, object], context: PlanContext
) -> None:
    request = context.request.model_copy(update=request_updates)
    validated = validate_analysis_plan(
        AnalysisPlan(study_id="quality-test", analyses=[spec]),
        replace(context, request=request),
    )

    assert validated.analyses[0].method == spec.method


def test_normality_p_cannot_be_the_only_method_rationale(context: PlanContext) -> None:
    plan = AnalysisPlan(
        study_id="quality-test",
        analyses=[
            analysis_spec(
                selection_rationale="normality_p > 0.05",
                diagnostics_considered=["normality_test"],
            )
        ],
    )

    with pytest.raises(ValueError, match="normality"):
        validate_analysis_plan(plan, context)
