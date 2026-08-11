"""Schema-level policy checks for conditional photo observations."""

from __future__ import annotations

import re

import pandas as pd

from earphone_wear.models import QualityIssue

REQUIRED_COLUMNS = {
    "photo_id",
    "participant_id",
    "side",
    "timepoint_id",
    "consent_confirmed",
    "authorized_for_analysis",
    "file_sha256",
    "image_quality",
    "observation_text",
}
ALLOWED_SIDES = {"left", "right", "bilateral", "not_applicable"}
ALLOWED_IMAGE_QUALITY = {"adequate", "limited", "unusable"}

_MEDICAL_PATTERN = re.compile(
    r"(?i)(diagnos|inflamm|allerg|nerve damage|tissue injur|"
    r"诊断|炎症|过敏|神经损伤|组织损伤|软组织损伤)"
)
_CAUSAL_PATTERN = re.compile(
    r"(?i)(caused by|causes?|proves?|because of|导致|造成|证明|唯一原因)"
)


def _truthy(value: object) -> bool:
    return value is True or str(value).strip().lower() in {"true", "1", "yes", "y"}


def _row_id(row: pd.Series, index: object) -> str:
    value = row.get("photo_id")
    return str(value) if pd.notna(value) and str(value).strip() else f"row:{index}"


def _issue(
    code: str,
    severity: str,
    message: str,
    affected: list[str],
    *,
    evidence: dict[str, object] | None = None,
    remediation: str,
) -> QualityIssue:
    return QualityIssue(
        code=code,
        severity=severity,  # type: ignore[arg-type]
        scope="photo",
        message=message,
        affected_ids=affected,
        evidence=evidence or {},
        remediation=remediation,
    )


def validate_photo_observations(rows: pd.DataFrame) -> list[QualityIssue]:
    """Validate consent, traceability, quality and observation-only wording."""

    missing_columns = sorted(REQUIRED_COLUMNS.difference(rows.columns))
    if missing_columns:
        return [
            _issue(
                "PHOTO_REQUIRED_COLUMN_MISSING",
                "blocking",
                "Photo observation table is missing required columns.",
                [],
                evidence={"columns": missing_columns},
                remediation="Add all required photo observation fields.",
            )
        ]

    issues: list[QualityIssue] = []
    for index, row in rows.iterrows():
        affected = [_row_id(row, index)]

        if not _truthy(row["consent_confirmed"]):
            issues.append(
                _issue(
                    "PHOTO_CONSENT_MISSING",
                    "blocking",
                    "Photo consent is not confirmed.",
                    affected,
                    remediation="Exclude the photo or document valid consent.",
                )
            )
        if not _truthy(row["authorized_for_analysis"]):
            issues.append(
                _issue(
                    "PHOTO_ANALYSIS_NOT_AUTHORIZED",
                    "blocking",
                    "The photo is not authorized for analysis.",
                    affected,
                    remediation="Exclude the photo or obtain analysis authorization.",
                )
            )

        mapping_fields = ["photo_id", "participant_id", "side", "timepoint_id"]
        missing_mapping = [
            field
            for field in mapping_fields
            if pd.isna(row[field]) or not str(row[field]).strip()
        ]
        if missing_mapping:
            issues.append(
                _issue(
                    "PHOTO_MAPPING_INCOMPLETE",
                    "blocking",
                    "Photo-to-study mapping is incomplete.",
                    affected,
                    evidence={"fields": missing_mapping},
                    remediation="Supply participant, side and timepoint mappings.",
                )
            )

        side = str(row["side"]).strip().lower()
        if side not in ALLOWED_SIDES:
            issues.append(
                _issue(
                    "PHOTO_SIDE_INVALID",
                    "blocking",
                    "Photo side has an unsupported value.",
                    affected,
                    evidence={"value": row["side"]},
                    remediation="Use left, right, bilateral, or not_applicable.",
                )
            )

        file_hash = str(row["file_sha256"]).strip().lower()
        if re.fullmatch(r"[0-9a-f]{64}", file_hash) is None:
            issues.append(
                _issue(
                    "PHOTO_HASH_INVALID",
                    "blocking",
                    "Photo file_sha256 is absent or invalid.",
                    affected,
                    remediation="Calculate and store the source image SHA-256 hash.",
                )
            )

        quality = str(row["image_quality"]).strip().lower()
        if quality not in ALLOWED_IMAGE_QUALITY:
            issues.append(
                _issue(
                    "PHOTO_IMAGE_QUALITY_INVALID",
                    "blocking",
                    "image_quality has an unsupported value.",
                    affected,
                    evidence={"value": row["image_quality"]},
                    remediation="Use adequate, limited, or unusable.",
                )
            )
        elif quality == "unusable":
            issues.append(
                _issue(
                    "PHOTO_IMAGE_UNUSABLE",
                    "warning",
                    "The photo is marked unusable and must not support findings.",
                    affected,
                    remediation="Exclude it from evidence or replace the source image.",
                )
            )

        observation = "" if pd.isna(row["observation_text"]) else str(row["observation_text"])
        if not observation.strip():
            issues.append(
                _issue(
                    "PHOTO_OBSERVATION_MISSING",
                    "blocking",
                    "Photo observation text is missing.",
                    affected,
                    remediation="Record a literal, non-diagnostic visual observation.",
                )
            )
        if _MEDICAL_PATTERN.search(observation):
            issues.append(
                _issue(
                    "PHOTO_MEDICAL_CLAIM",
                    "blocking",
                    "Photo text contains a medical or diagnostic claim.",
                    affected,
                    remediation="Rewrite as a literal visual observation only.",
                )
            )
        if _CAUSAL_PATTERN.search(observation):
            issues.append(
                _issue(
                    "PHOTO_CAUSAL_CLAIM",
                    "blocking",
                    "Photo text makes an unsupported causal claim.",
                    affected,
                    remediation="Separate observation from hypothesis and remove causality.",
                )
            )

    return issues
