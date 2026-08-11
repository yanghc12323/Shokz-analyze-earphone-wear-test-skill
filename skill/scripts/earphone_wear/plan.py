"""Validation boundary for Agent-generated statistical analysis plans."""

from __future__ import annotations

from dataclasses import dataclass

from .ingest import CanonicalData
from .models import AnalysisPlan, AnalysisSpec, ResolvedRequest
from .quality import GateDecision


@dataclass(frozen=True, slots=True)
class PlanContext:
    request: ResolvedRequest
    data: CanonicalData
    gate: GateDecision


def _allowed_methods(spec: AnalysisSpec) -> set[str]:
    if not spec.inference_eligible:
        return {"descriptive"}
    if spec.outcome_type in {"continuous", "ordinal"}:
        if spec.design == "independent" and spec.group_count == 2:
            return {"welch_t", "mann_whitney"}
        if spec.design == "paired" and spec.group_count == 2:
            return {"paired_t", "wilcoxon"}
        if spec.design == "independent" and spec.group_count >= 3:
            return {"welch_anova", "kruskal_wallis"}
        if spec.design == "repeated_measures" and spec.group_count >= 2:
            return {"mixed_effects", "friedman"}
    if spec.outcome_type in {"binary", "categorical"}:
        if spec.design == "independent":
            return {"chi_square", "fisher_exact"}
        if spec.design == "paired" and spec.group_count == 2:
            return {"mcnemar"}
        if spec.design == "repeated_measures" and spec.group_count >= 3:
            return {"cochran_q", "mixed_effects_logistic"}
    if spec.outcome_type == "time_to_event" and spec.design == "independent":
        return {"kaplan_meier_logrank"}
    return set()


def _outcome_exists(spec: AnalysisSpec, context: PlanContext) -> bool:
    measurements = context.data.measurements
    if spec.outcome in measurements.columns:
        return True
    if "metric_id" in measurements.columns:
        metric_ids = measurements["metric_id"].astype("string").dropna()
        return spec.outcome in set(metric_ids.tolist())
    return False


def _validate_gate(spec: AnalysisSpec, context: PlanContext) -> None:
    if context.gate.run_blocked:
        raise ValueError("analysis plan cannot run while the run quality gate is blocked")
    if context.gate.scope_status.get("quantitative") == "blocked":
        raise ValueError("analysis plan cannot run while the quantitative scope is blocked")
    if context.gate.scope_status.get(f"metric:{spec.outcome}") == "blocked":
        raise ValueError(f"analysis outcome is blocked by the metric gate: {spec.outcome}")
    if spec.comparison_id and (
        context.gate.scope_status.get(f"comparison:{spec.comparison_id}") == "blocked"
    ):
        raise ValueError(f"analysis comparison is blocked: {spec.comparison_id}")


def _validate_decision_trace(spec: AnalysisSpec) -> None:
    if not spec.inference_eligible:
        return
    if not spec.effect_size:
        raise ValueError(f"{spec.analysis_id}: effect_size is required for inference")
    if spec.confidence_level is None:
        raise ValueError(f"{spec.analysis_id}: confidence_level is required for inference")
    if not spec.multiplicity_strategy:
        raise ValueError(f"{spec.analysis_id}: multiplicity_strategy is required for inference")
    if not spec.diagnostics_considered:
        raise ValueError(f"{spec.analysis_id}: diagnostics_considered is required")
    if not spec.rejected_alternatives:
        raise ValueError(f"{spec.analysis_id}: at least one rejected alternative is required")

    rationale = spec.selection_rationale.lower().replace(" ", "")
    normality_only = (
        "normality_p" in rationale
        and set(spec.diagnostics_considered) <= {"normality_test", "shapiro_wilk"}
    )
    if normality_only:
        raise ValueError(
            f"{spec.analysis_id}: normality p value cannot be the sole method rationale"
        )


def _validate_pairing(spec: AnalysisSpec, context: PlanContext) -> None:
    if spec.design not in {"paired", "repeated_measures"}:
        return
    if not spec.pairing_key:
        raise ValueError(f"{spec.analysis_id}: pairing_key is required for {spec.design}")
    if spec.pairing_key not in context.data.measurements.columns:
        raise ValueError(
            f"{spec.analysis_id}: pairing_key '{spec.pairing_key}' is absent from measurements"
        )
    if context.request.pairing_key != spec.pairing_key:
        raise ValueError(
            f"{spec.analysis_id}: pairing_key differs from the resolved request"
        )


def _validate_survival_fields(spec: AnalysisSpec, context: PlanContext) -> None:
    if spec.outcome_type != "time_to_event":
        return
    if not spec.duration_field:
        raise ValueError(f"{spec.analysis_id}: duration_field is required for time-to-event analysis")
    if not spec.event_status_field:
        raise ValueError(
            f"{spec.analysis_id}: event_status_field is required for time-to-event analysis"
        )
    missing = [
        field
        for field in (spec.duration_field, spec.event_status_field)
        if field not in context.data.measurements.columns
    ]
    if missing:
        raise ValueError(
            f"{spec.analysis_id}: survival fields absent from measurements: {', '.join(missing)}"
        )


def _validate_spec(spec: AnalysisSpec, context: PlanContext) -> None:
    _validate_gate(spec, context)
    if not _outcome_exists(spec, context):
        raise ValueError(f"{spec.analysis_id}: outcome is absent from canonical data: {spec.outcome}")
    if spec.design != context.request.analysis_design:
        raise ValueError(
            f"{spec.analysis_id}: design differs from resolved request "
            f"({spec.design} != {context.request.analysis_design})"
        )
    allowed = _allowed_methods(spec)
    if spec.method not in allowed:
        raise ValueError(
            f"{spec.analysis_id}: method '{spec.method}' is incompatible with "
            f"{spec.outcome_type}/{spec.design}/group_count={spec.group_count}; "
            f"allowed={sorted(allowed)}"
        )
    _validate_pairing(spec, context)
    _validate_survival_fields(spec, context)
    _validate_decision_trace(spec)


def validate_analysis_plan(plan: AnalysisPlan, context: PlanContext) -> AnalysisPlan:
    """Reject unauditable or method-incompatible Agent plans before execution."""

    if plan.study_id != context.request.study_id:
        raise ValueError("analysis plan study_id differs from resolved request")
    if not plan.analyses:
        raise ValueError("analysis plan must contain at least one analysis")
    analysis_ids = [spec.analysis_id for spec in plan.analyses]
    if len(analysis_ids) != len(set(analysis_ids)):
        raise ValueError("analysis_id values must be unique")
    for spec in plan.analyses:
        _validate_spec(spec, context)
    return plan
