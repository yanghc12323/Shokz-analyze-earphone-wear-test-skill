"""Versioned machine-readable contracts shared by agents and the analysis engine."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SchemaVersion = Literal["1.0"]
DecisionMode = Literal["evidence_only", "pass_fail"]
AnalysisDesign = Literal["independent", "paired", "repeated_measures"]
QualitySeverity = Literal["blocking", "warning", "info"]
QualityScope = Literal["run", "metric", "comparison", "photo"]


class ContractModel(BaseModel):
    """Base contract with strict fields and an explicit schema version."""

    model_config = ConfigDict(extra="forbid")

    schema_version: SchemaVersion = "1.0"


class CriterionBase(ContractModel):
    """Common provenance required for every business criterion."""

    metric_id: str = Field(min_length=1)
    value: float
    source: str = Field(min_length=1)
    version: str = Field(min_length=1)
    unit: str | None = None


class Benchmark(CriterionBase):
    kind: Literal["benchmark"] = "benchmark"


class Target(CriterionBase):
    kind: Literal["target"] = "target"


class PassThreshold(CriterionBase):
    kind: Literal["pass_threshold"] = "pass_threshold"
    operator: Literal["ge", "gt", "le", "lt", "eq"]


class CompetitorMean(CriterionBase):
    kind: Literal["competitor_mean"] = "competitor_mean"


BusinessCriterion = Annotated[
    Benchmark | Target | PassThreshold | CompetitorMean,
    Field(discriminator="kind"),
]


class ResolvedRequest(ContractModel):
    """Frozen interpretation of the user's natural-language request."""

    study_id: str = Field(min_length=1)
    decision_mode: DecisionMode = "evidence_only"
    analysis_design: AnalysisDesign = "independent"
    pairing_key: str | None = None
    request_summary: str | None = None
    primary_metrics: list[str] = Field(default_factory=list)
    comparison_ids: list[str] = Field(default_factory=list)
    benchmark: Benchmark | None = None
    target: Target | None = None
    pass_threshold: PassThreshold | None = None
    competitor_mean: CompetitorMean | None = None
    additional_criteria: list[BusinessCriterion] = Field(default_factory=list)
    photo_analysis_requested: bool = False

    @model_validator(mode="after")
    def require_threshold_for_pass_fail(self) -> ResolvedRequest:
        if self.decision_mode == "pass_fail" and self.pass_threshold is None:
            raise ValueError(
                "decision_mode='pass_fail' requires a versioned pass_threshold source"
            )
        return self


CompletenessStatus = Literal[
    "provided",
    "inferred",
    "required_missing",
    "recommended_missing",
    "optional",
]


class CompletenessItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1)
    status: CompletenessStatus
    value: object | None = None
    evidence_source: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    note: str | None = None


class InputCompleteness(ContractModel):
    study_id: str = Field(min_length=1)
    items: list[CompletenessItem] = Field(default_factory=list)


class QualityIssue(ContractModel):
    code: str = Field(min_length=1)
    severity: QualitySeverity
    scope: QualityScope
    message: str = Field(min_length=1)
    affected_ids: list[str] = Field(default_factory=list)
    evidence: dict[str, object] = Field(default_factory=dict)
    remediation: str | None = None


OutcomeType = Literal["continuous", "ordinal", "binary", "categorical", "time_to_event"]


class RejectedMethod(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class AnalysisSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: str = Field(min_length=1)
    outcome: str = Field(min_length=1)
    outcome_type: OutcomeType
    role: Literal["primary", "secondary", "exploratory"]
    design: AnalysisDesign
    group_count: int = Field(ge=1)
    method: str = Field(min_length=1)
    inference_eligible: bool = True
    effect_size: str | None = None
    confidence_level: float | None = Field(default=0.95, gt=0.0, lt=1.0)
    multiplicity_strategy: str | None = None
    pairing_key: str | None = None
    duration_field: str | None = None
    event_status_field: str | None = None
    group_field: str = "group_id"
    value_field: str = "value"
    comparison_id: str | None = None
    family_id: str | None = None
    selection_rationale: str = Field(min_length=1)
    diagnostics_considered: list[str] = Field(default_factory=list)
    rejected_alternatives: list[RejectedMethod] = Field(default_factory=list)


class AnalysisPlan(ContractModel):
    study_id: str = Field(min_length=1)
    analyses: list[AnalysisSpec] = Field(default_factory=list)


class ArtifactEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    role: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class RunManifest(ContractModel):
    run_id: str = Field(min_length=1)
    study_id: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    report_status: Literal[
        "analysis_blocked",
        "pending_human_factors_review",
        "changes_requested",
        "approved",
        "released",
    ] = "pending_human_factors_review"
    input_hashes: dict[str, str] = Field(default_factory=dict)
    artifacts: list[ArtifactEntry] = Field(default_factory=list)
    software_versions: dict[str, str] = Field(default_factory=dict)
