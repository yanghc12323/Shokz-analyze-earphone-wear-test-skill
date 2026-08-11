"""Validation and aggregation for anonymized qualitative coding rows."""

from __future__ import annotations

import re
from collections.abc import Iterable

import pandas as pd

from earphone_wear.models import QualityIssue

REQUIRED_COLUMNS = {
    "participant_id",
    "condition_id",
    "timepoint_id",
    "code",
    "code_type",
    "confidence",
    "evidence_excerpt",
}
ALLOWED_CODE_TYPES = {"fixed", "open"}
LOW_CONFIDENCE_THRESHOLD = 0.60

_IDENTIFIER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?i)(姓名|名字|name)\s*[:：]\s*[\u4e00-\u9fff]{2,4}"
        ),
        r"\1：[REDACTED]",
    ),
    (
        re.compile(r"(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}"),
        "[REDACTED_EMAIL]",
    ),
    (
        re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)"),
        "[REDACTED_PHONE]",
    ),
    (re.compile(r"(?<!\d)\d{6,}(?!\d)"), "[REDACTED_ID]"),
)


def redact_evidence(value: object) -> str:
    """Remove common direct identifiers from an evidence excerpt."""

    text = "" if pd.isna(value) else str(value)  # type: ignore[call-overload]
    for pattern, replacement in _IDENTIFIER_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _row_id(row: pd.Series, index: object) -> str:
    participant = row.get("participant_id")
    if pd.notna(participant) and str(participant).strip():
        return str(participant)
    return f"row:{index}"


def _missing(value: object) -> bool:
    return pd.isna(value) or not str(value).strip()  # type: ignore[call-overload]


def validate_code_rows(rows: pd.DataFrame) -> list[QualityIssue]:
    """Return deterministic, scoped issues for qualitative code rows."""

    issues: list[QualityIssue] = []
    missing_columns = sorted(REQUIRED_COLUMNS.difference(rows.columns))
    if missing_columns:
        return [
            QualityIssue(
                code="QUALITATIVE_REQUIRED_COLUMN_MISSING",
                severity="blocking",
                scope="metric",
                message="Qualitative code table is missing required columns.",
                evidence={"columns": missing_columns},
                remediation="Add the required columns before qualitative analysis.",
            )
        ]

    for index, row in rows.iterrows():
        affected = [_row_id(row, index)]
        missing_fields = [
            column for column in sorted(REQUIRED_COLUMNS) if _missing(row[column])
        ]
        if missing_fields:
            issues.append(
                QualityIssue(
                    code="QUALITATIVE_REQUIRED_FIELD_MISSING",
                    severity="blocking",
                    scope="metric",
                    message="A qualitative code row has missing required values.",
                    affected_ids=affected,
                    evidence={"fields": missing_fields},
                    remediation="Complete or remove the affected coding row.",
                )
            )

        code_type = str(row["code_type"]).strip().lower()
        if code_type not in ALLOWED_CODE_TYPES:
            issues.append(
                QualityIssue(
                    code="QUALITATIVE_CODE_TYPE_INVALID",
                    severity="blocking",
                    scope="metric",
                    message="code_type must be 'fixed' or 'open'.",
                    affected_ids=affected,
                    evidence={"value": row["code_type"]},
                    remediation="Map the code to the fixed codebook or label it open.",
                )
            )

        confidence = pd.to_numeric(pd.Series([row["confidence"]]), errors="coerce").iloc[0]
        if pd.isna(confidence) or not 0.0 <= float(confidence) <= 1.0:
            issues.append(
                QualityIssue(
                    code="QUALITATIVE_CONFIDENCE_INVALID",
                    severity="blocking",
                    scope="metric",
                    message="confidence must be a number from 0 through 1.",
                    affected_ids=affected,
                    evidence={"value": str(row["confidence"])},
                    remediation="Supply a calibrated confidence value from 0 to 1.",
                )
            )
        elif float(confidence) < LOW_CONFIDENCE_THRESHOLD:
            issues.append(
                QualityIssue(
                    code="QUALITATIVE_LOW_CONFIDENCE",
                    severity="warning",
                    scope="metric",
                    message="A qualitative code has confidence below 0.60.",
                    affected_ids=affected,
                    evidence={"confidence": float(confidence)},
                    remediation="Review the coding decision or disclose the uncertainty.",
                )
            )

    return issues


def prepare_code_rows(rows: pd.DataFrame) -> pd.DataFrame:
    """Return a copy safe for persistence, with evidence identifiers redacted."""

    prepared = rows.copy()
    if "evidence_excerpt" in prepared.columns:
        prepared["evidence_excerpt"] = prepared["evidence_excerpt"].map(redact_evidence)
    return prepared


def aggregate_codes(rows: pd.DataFrame) -> pd.DataFrame:
    """Aggregate mentions without conflating them with unique participants."""

    prepared = prepare_code_rows(rows)
    group_columns = ["code", "code_type"]
    summary = (
        prepared.groupby(group_columns, dropna=False, sort=True)
        .agg(
            mention_count=("code", "size"),
            participant_count=("participant_id", "nunique"),
            condition_count=("condition_id", "nunique"),
            timepoint_count=("timepoint_id", "nunique"),
            mean_confidence=("confidence", "mean"),
        )
        .reset_index()
    )
    return summary


def issue_codes(issues: Iterable[QualityIssue]) -> set[str]:
    """Return stable issue codes for downstream gate summaries."""

    return {issue.code for issue in issues}
