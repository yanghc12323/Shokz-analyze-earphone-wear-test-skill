"""Deterministic completeness disclosure, subject flow, and scoped quality gates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from .ingest import CanonicalData
from .models import CompletenessItem, InputCompleteness, QualityIssue, ResolvedRequest

ScopeStatus = Literal["ready", "warning", "partial", "blocked", "not_requested"]


@dataclass(slots=True)
class GateDecision:
    run_blocked: bool
    scope_status: dict[str, ScopeStatus]


@dataclass(slots=True)
class QualityEvaluation:
    completeness: InputCompleteness
    issues: list[QualityIssue]
    subject_flow: pd.DataFrame
    gate: GateDecision

    @property
    def run_blocked(self) -> bool:
        return self.gate.run_blocked

    @property
    def scope_status(self) -> dict[str, ScopeStatus]:
        return self.gate.scope_status


def _series(frame: pd.DataFrame, column: str) -> pd.Series:
    if column in frame.columns:
        return frame[column]
    return pd.Series([pd.NA] * len(frame), index=frame.index, dtype="object")


def _true_mask(series: pd.Series) -> pd.Series:
    return series.astype("boolean").eq(True).fillna(False)


def _false_mask(series: pd.Series) -> pd.Series:
    return series.astype("boolean").eq(False).fillna(False)


def _nonblank_mask(series: pd.Series) -> pd.Series:
    strings = series.astype("string").str.strip()
    return strings.notna() & strings.ne("")


def _row_ids(frame: pd.DataFrame, mask: pd.Series, preferred: str) -> list[str]:
    if preferred in frame.columns:
        return [str(value) for value in frame.loc[mask, preferred].tolist()]
    return [str(value) for value in frame.index[mask].tolist()]


def _issue(
    code: str,
    severity: Literal["blocking", "warning", "info"],
    scope: Literal["run", "metric", "comparison", "photo"],
    message: str,
    *,
    affected_ids: list[str] | None = None,
    evidence: dict[str, object] | None = None,
    remediation: str | None = None,
) -> QualityIssue:
    return QualityIssue(
        code=code,
        severity=severity,
        scope=scope,
        message=message,
        affected_ids=affected_ids or [],
        evidence=evidence or {},
        remediation=remediation,
    )


def build_subject_flow(participants: pd.DataFrame) -> pd.DataFrame:
    """Count observable flow states without inferring missing exclusion reasons."""

    participant_ids = _series(participants, "participant_id")
    completed = _true_mask(_series(participants, "completed"))
    included = _true_mask(_series(participants, "included"))
    excluded = _false_mask(_series(participants, "included"))

    rows: list[dict[str, object]] = []

    def add_counts(group_id: str, frame: pd.DataFrame) -> None:
        indices = frame.index
        rows.extend(
            [
                {
                    "stage": "recruited",
                    "group_id": group_id,
                    "count": int(participant_ids.loc[indices].dropna().nunique()),
                },
                {
                    "stage": "completed",
                    "group_id": group_id,
                    "count": int(completed.loc[indices].sum()),
                },
                {
                    "stage": "included",
                    "group_id": group_id,
                    "count": int(included.loc[indices].sum()),
                },
                {
                    "stage": "excluded",
                    "group_id": group_id,
                    "count": int(excluded.loc[indices].sum()),
                },
            ]
        )

    add_counts("all", participants)
    if "group_id" in participants.columns:
        group_values = participants["group_id"].astype("string").fillna("unassigned")
        for group_id in sorted(group_values.unique().tolist()):
            add_counts(str(group_id), participants.loc[group_values.eq(group_id)])
    return pd.DataFrame(rows, columns=["stage", "group_id", "count"])


def _build_completeness(data: CanonicalData, request: ResolvedRequest) -> InputCompleteness:
    items = [
        CompletenessItem(field="study_id", status="provided", value=request.study_id),
        CompletenessItem(
            field="primary_metrics",
            status="provided" if request.primary_metrics else "recommended_missing",
            value=request.primary_metrics or None,
        ),
        CompletenessItem(
            field="pass_threshold",
            status=(
                "provided"
                if request.pass_threshold is not None
                else "required_missing"
                if request.decision_mode == "pass_fail"
                else "optional"
            ),
            value=(
                request.pass_threshold.model_dump(mode="json")
                if request.pass_threshold is not None
                else None
            ),
        ),
        CompletenessItem(
            field="pairing_key",
            status=(
                "provided"
                if request.pairing_key
                else "required_missing"
                if request.analysis_design in {"paired", "repeated_measures"}
                else "optional"
            ),
            value=request.pairing_key,
        ),
        CompletenessItem(
            field="photo_manifest",
            status=(
                "provided"
                if request.photo_analysis_requested and not data.photo_manifest.empty
                else "required_missing"
                if request.photo_analysis_requested
                else "optional"
            ),
        ),
    ]
    return InputCompleteness(study_id=request.study_id, items=items)


def _participant_rules(data: CanonicalData) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    participants = data.participants
    ids = _series(participants, "participant_id").astype("string").str.strip()
    duplicate_mask = ids.notna() & ids.duplicated(keep=False)
    if duplicate_mask.any():
        issues.append(
            _issue(
                "DUPLICATE_PARTICIPANT_ID",
                "blocking",
                "run",
                "Participant identifiers are not unique.",
                affected_ids=sorted(ids[duplicate_mask].dropna().unique().tolist()),
                evidence={"row_ids": _row_ids(participants, duplicate_mask, "participant_id")},
                remediation="Resolve duplicate anonymous IDs before analysis.",
            )
        )

    inclusion_conflict = _true_mask(_series(participants, "included")) & _nonblank_mask(
        _series(participants, "exclusion_reason")
    )
    if inclusion_conflict.any():
        issues.append(
            _issue(
                "INCLUSION_EXCLUSION_CONFLICT",
                "blocking",
                "run",
                "Included participants also have an exclusion reason.",
                evidence={
                    "row_ids": _row_ids(participants, inclusion_conflict, "participant_id")
                },
                remediation="Confirm final inclusion status and the factual exclusion reason.",
            )
        )

    flow_mismatch = _true_mask(_series(participants, "included")) & _false_mask(
        _series(participants, "completed")
    )
    if flow_mismatch.any():
        issues.append(
            _issue(
                "SAMPLE_FLOW_MISMATCH",
                "warning",
                "run",
                "Some included participants are marked as not completing the protocol.",
                evidence={"row_ids": _row_ids(participants, flow_mismatch, "participant_id")},
                remediation="Confirm whether partial completers belong in each analysis population.",
            )
        )
    return issues


def _foreign_key_rules(data: CanonicalData) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    known = set(
        _series(data.participants, "participant_id")
        .astype("string")
        .str.strip()
        .dropna()
        .tolist()
    )
    sources: list[tuple[str, pd.DataFrame, Literal["run", "photo"]]] = [
        ("measurements", data.measurements, "run"),
        ("events_feedback", data.events_feedback, "run"),
        ("photo_manifest", data.photo_manifest, "photo"),
    ]
    for table_name, frame, scope in sources:
        if "participant_id" not in frame.columns:
            continue
        referenced = _series(frame, "participant_id").astype("string").str.strip()
        unmatched = referenced.notna() & referenced.ne("") & ~referenced.isin(known)
        if unmatched.any():
            issues.append(
                _issue(
                    "FOREIGN_KEY_UNMATCHED",
                    "blocking",
                    scope,
                    f"{table_name} contains participant IDs absent from participants.",
                    affected_ids=sorted(referenced[unmatched].dropna().unique().tolist()),
                    evidence={"table": table_name, "row_count": int(unmatched.sum())},
                    remediation="Correct the anonymous participant mapping.",
                )
            )
    return issues


def _measurement_rules(data: CanonicalData) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    frame = data.measurements
    metric_ids = _series(frame, "metric_id").astype("string").fillna("unknown_metric")

    direction = _series(frame, "scale_direction").astype("string").str.strip()
    unknown_direction = direction.isna() | ~direction.isin(
        ["higher_is_better", "lower_is_better", "neutral"]
    )
    if unknown_direction.any():
        affected = sorted(metric_ids[unknown_direction].unique().tolist())
        issues.append(
            _issue(
                "SCALE_DIRECTION_UNKNOWN",
                "blocking",
                "metric",
                "Scale direction is missing or unsupported.",
                affected_ids=affected,
                evidence={"row_ids": _row_ids(frame, unknown_direction, "measurement_id")},
                remediation="Provide the factual scale direction in the data dictionary.",
            )
        )

    value = pd.to_numeric(_series(frame, "value"), errors="coerce")
    scale_min = pd.to_numeric(_series(frame, "scale_min"), errors="coerce")
    scale_max = pd.to_numeric(_series(frame, "scale_max"), errors="coerce")
    out_of_range = value.notna() & (
        (scale_min.notna() & value.lt(scale_min)) | (scale_max.notna() & value.gt(scale_max))
    )
    if out_of_range.any():
        issues.append(
            _issue(
                "VALUE_OUT_OF_RANGE",
                "blocking",
                "metric",
                "Observed values fall outside the declared scale range.",
                affected_ids=sorted(metric_ids[out_of_range].unique().tolist()),
                evidence={"row_ids": _row_ids(frame, out_of_range, "measurement_id")},
                remediation="Correct the value or the documented scale range from source evidence.",
            )
        )

    onset = pd.to_numeric(_series(frame, "discomfort_onset_min"), errors="coerce")
    duration = pd.to_numeric(_series(frame, "wear_duration_min"), errors="coerce")
    occurred = _true_mask(_series(frame, "discomfort_occurred"))
    ambiguous_zero = onset.eq(0) & ~occurred
    if ambiguous_zero.any():
        issues.append(
            _issue(
                "DISCOMFORT_ZERO_AMBIGUOUS",
                "warning",
                "metric",
                "Zero onset is present without a confirmed discomfort event.",
                affected_ids=sorted(metric_ids[ambiguous_zero].unique().tolist()),
                evidence={"row_ids": _row_ids(frame, ambiguous_zero, "measurement_id")},
                remediation="Clarify whether zero means immediate onset or no event.",
            )
        )

    onset_after_duration = onset.notna() & duration.notna() & onset.gt(duration)
    if onset_after_duration.any():
        issues.append(
            _issue(
                "ONSET_AFTER_WEAR_DURATION",
                "blocking",
                "metric",
                "Discomfort onset exceeds observed wear duration.",
                affected_ids=sorted(metric_ids[onset_after_duration].unique().tolist()),
                evidence={
                    "row_ids": _row_ids(frame, onset_after_duration, "measurement_id")
                },
                remediation="Correct onset or wear duration from the source record.",
            )
        )

    for metric_id, group in frame.assign(_metric_id=metric_ids).groupby("_metric_id"):
        missing_rate = float(pd.to_numeric(group["value"], errors="coerce").isna().mean())
        if missing_rate > 0.20:
            issues.append(
                _issue(
                    "EXCESSIVE_MISSINGNESS",
                    "warning",
                    "metric",
                    "Metric missingness exceeds the 20% disclosure threshold.",
                    affected_ids=[str(metric_id)],
                    evidence={"missing_rate": missing_rate, "threshold": 0.20},
                    remediation="Inspect missingness patterns and limit inferential claims if needed.",
                )
            )
    return issues


def _comparison_rules(data: CanonicalData, request: ResolvedRequest) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    if request.analysis_design in {"paired", "repeated_measures"} and (
        not request.pairing_key or request.pairing_key not in data.measurements.columns
    ):
        issues.append(
            _issue(
                "PAIRING_KEY_MISSING",
                "blocking",
                "comparison",
                "The requested paired/repeated comparison has no valid pairing key.",
                affected_ids=request.comparison_ids,
                remediation="Provide the factual pairing key; human confirmation cannot infer it.",
            )
        )

    participants = data.participants
    if "group_id" not in participants.columns:
        return issues
    included = _true_mask(_series(participants, "included"))
    counts = participants.loc[included, "group_id"].astype("string").dropna().value_counts()
    if len(counts) >= 2:
        smallest = int(counts.min())
        largest = int(counts.max())
        if smallest > 0 and largest / smallest > 3:
            issues.append(
                _issue(
                    "EXTREME_GROUP_IMBALANCE",
                    "warning",
                    "comparison",
                    "Included group sizes have a ratio greater than 3:1.",
                    affected_ids=request.comparison_ids,
                    evidence={"group_counts": counts.to_dict(), "ratio": largest / smallest},
                    remediation="Use methods robust to imbalance and disclose the limitation.",
                )
            )
        if smallest < 10:
            issues.append(
                _issue(
                    "SMALL_GROUP_SIZE",
                    "warning",
                    "comparison",
                    "At least one included group has fewer than 10 participants.",
                    affected_ids=request.comparison_ids,
                    evidence={"group_counts": counts.to_dict(), "threshold": 10},
                    remediation="Emphasize uncertainty and consider descriptive-only reporting.",
                )
            )
    return issues


def _photo_rules(data: CanonicalData, request: ResolvedRequest) -> list[QualityIssue]:
    if not request.photo_analysis_requested:
        return []
    frame = data.photo_manifest
    issues: list[QualityIssue] = []
    photo_ids = _series(frame, "photo_id").astype("string").fillna("unknown_photo")
    consent_ok = _true_mask(_series(frame, "consent_confirmed")) & _true_mask(
        _series(frame, "authorized_for_analysis")
    )
    if frame.empty or not consent_ok.all():
        affected = photo_ids[~consent_ok].tolist() if not frame.empty else []
        issues.append(
            _issue(
                "PHOTO_CONSENT_MISSING",
                "blocking",
                "photo",
                "Photo consent or run-specific analysis authorization is missing.",
                affected_ids=[str(value) for value in affected],
                remediation="Document consent and authorization; otherwise keep photos disabled.",
            )
        )

    required = ["participant_id", "file_name", "side", "timepoint_id"]
    incomplete = pd.Series(False, index=frame.index)
    for column in required:
        incomplete |= ~_nonblank_mask(_series(frame, column))
    if incomplete.any():
        issues.append(
            _issue(
                "PHOTO_MAPPING_INCOMPLETE",
                "blocking",
                "photo",
                "Photo-to-participant, side, timepoint, or filename mapping is incomplete.",
                affected_ids=[str(value) for value in photo_ids[incomplete].tolist()],
                evidence={"row_ids": _row_ids(frame, incomplete, "photo_id")},
                remediation="Complete every required mapping field before photo analysis.",
            )
        )
    return issues


def _gate_decision(issues: list[QualityIssue], request: ResolvedRequest) -> GateDecision:
    statuses: dict[str, ScopeStatus] = {
        "quantitative": "ready",
        "photo": "ready" if request.photo_analysis_requested else "not_requested",
    }
    for comparison_id in request.comparison_ids:
        statuses[f"comparison:{comparison_id}"] = "ready"

    run_blocked = any(
        issue.severity == "blocking" and issue.scope == "run" for issue in issues
    )
    if run_blocked:
        for key, status in list(statuses.items()):
            if status != "not_requested":
                statuses[key] = "blocked"
        return GateDecision(run_blocked=True, scope_status=statuses)

    for issue in issues:
        if issue.scope == "photo":
            key_names = ["photo"]
        elif issue.scope == "comparison":
            affected = issue.affected_ids or request.comparison_ids
            key_names = [f"comparison:{identifier}" for identifier in affected]
            if not key_names:
                key_names = ["comparison"]
        elif issue.scope == "metric":
            key_names = [f"metric:{identifier}" for identifier in issue.affected_ids]
        else:
            key_names = ["quantitative"]

        for key in key_names:
            current = statuses.setdefault(key, "ready")
            if issue.severity == "blocking":
                statuses[key] = "blocked"
            elif issue.severity == "warning" and current == "ready":
                statuses[key] = "warning"
    return GateDecision(run_blocked=False, scope_status=statuses)


def evaluate_quality(data: CanonicalData, request: ResolvedRequest) -> QualityEvaluation:
    """Evaluate stable named rules and return scope-aware execution authority."""

    issues = [
        *_participant_rules(data),
        *_foreign_key_rules(data),
        *_measurement_rules(data),
        *_comparison_rules(data, request),
        *_photo_rules(data, request),
    ]
    return QualityEvaluation(
        completeness=_build_completeness(data, request),
        issues=issues,
        subject_flow=build_subject_flow(data.participants),
        gate=_gate_decision(issues, request),
    )
