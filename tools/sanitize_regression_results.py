"""Recompute identifier-free historical regression baselines from legacy workbooks."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml

METRIC_HEADERS = {
    "comfort": "舒适性评分",
    "stability": "稳定性评分",
    "passive_noise_reduction": "被动降噪效果评分",
    "overall_wear": "整体佩戴感受评分",
}
GROUP_HEADER = "您佩戴的耳机类型（测试者在结束时告知，用于分类统计）"
GENDER_HEADER = "您的性别"
ONSET_HEADER = "从“戴上”到“开始感到不适想摘下”的时间（分钟）"
DURATION_HEADER = "实际总佩戴时间（分钟）"
EVENT_HEADER_CANDIDATES = {"discomfort_occurred", "event_status", "不适是否发生"}
DIRECT_IDENTIFIER_MARKERS = {
    "姓名",
    "名字",
    "邮箱",
    "邮件",
    "电话",
    "手机",
    "工号",
    "ip地址",
    "ip城市",
    "ip省份",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _round(value: float) -> float:
    return round(float(value), 10)


def _numeric_summary(series: pd.Series) -> dict[str, float | int | None]:
    values = pd.to_numeric(series, errors="coerce").dropna().astype(float)
    if values.empty:
        return {
            "n": 0,
            "mean": None,
            "sample_sd": None,
            "median": None,
            "min": None,
            "max": None,
        }
    return {
        "n": len(values),
        "mean": _round(values.mean()),
        "sample_sd": _round(values.std(ddof=1)) if len(values) > 1 else None,
        "median": _round(values.median()),
        "min": _round(values.min()),
        "max": _round(values.max()),
    }


def _counts(series: pd.Series) -> dict[str, int]:
    values = series.astype("string").str.strip()
    counts = values.loc[values.notna() & values.ne("")].value_counts()
    return {str(key): int(value) for key, value in sorted(counts.items())}


def _issue(
    code: str,
    *,
    severity: str,
    scope: str,
    message: str,
    evidence: dict[str, object],
    remediation: str,
) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "code": code,
        "severity": severity,
        "scope": scope,
        "message": message,
        "affected_ids": [],
        "evidence": evidence,
        "remediation": remediation,
    }


def build_sanitized_result(
    *,
    workbook: Path,
    batch_id: str,
    report_recruited_n: int | None,
    report_analyzed_n: int | None,
    report_group_counts: dict[str, int] | None,
    allow_blind_after_freeze: bool = False,
) -> dict[str, object]:
    """Read one legacy workbook and return aggregates with no identifiers or free text."""

    if (batch_id == "0806" or workbook.name.startswith("0806")) and not allow_blind_after_freeze:
        raise ValueError("0806 is blind-locked until a verified freeze manifest exists")
    frame = pd.read_excel(workbook, sheet_name=0, dtype=object)
    frame.columns = [str(column).strip() for column in frame.columns]
    required = [
        GROUP_HEADER,
        GENDER_HEADER,
        ONSET_HEADER,
        DURATION_HEADER,
        *METRIC_HEADERS.values(),
    ]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"legacy workbook is missing required analytical columns: {missing}")
    analytical = frame.loc[:, required].dropna(how="all").reset_index(drop=True)
    row_count = len(analytical)
    group_counts = _counts(analytical[GROUP_HEADER])
    gender_counts = _counts(analytical[GENDER_HEADER])
    metrics = {
        metric_id: _numeric_summary(analytical[header])
        for metric_id, header in METRIC_HEADERS.items()
    }
    onset = pd.to_numeric(analytical[ONSET_HEADER], errors="coerce")
    onset_nonblank = onset.dropna()
    zero_count = int(onset_nonblank.eq(0).sum())
    event_field_present = any(header in frame.columns for header in EVENT_HEADER_CANDIDATES)
    duration = _numeric_summary(analytical[DURATION_HEADER])

    issues: list[dict[str, object]] = []
    sorted_report_groups = (
        dict(sorted(report_group_counts.items())) if report_group_counts is not None else {}
    )
    flow_mismatch = bool(
        report_recruited_n is not None
        and report_analyzed_n is not None
        and report_group_counts is not None
        and (
            row_count != report_recruited_n
            or row_count != report_analyzed_n
            or group_counts != sorted_report_groups
        )
    )
    if flow_mismatch:
        issues.append(
            _issue(
                "SAMPLE_FLOW_MISMATCH",
                severity="warning",
                scope="run",
                message="Workbook rows, narrative recruitment, and report analysis populations disagree.",
                evidence={
                    "workbook_row_count": row_count,
                    "report_recruited_n": report_recruited_n,
                    "report_analyzed_n": report_analyzed_n,
                    "workbook_group_counts": group_counts,
                    "report_group_counts": sorted_report_groups,
                },
                remediation=(
                    "Confirm the frozen analysis population and factual exclusions before "
                    "using historical results as a comparison baseline."
                ),
            )
        )
    if zero_count and not event_field_present:
        issues.append(
            _issue(
                "DISCOMFORT_ZERO_AMBIGUOUS",
                severity="warning",
                scope="metric",
                message="Zero discomfort onset exists without a separate event-status definition.",
                evidence={
                    "zero_count": zero_count,
                    "nonblank_count": len(onset_nonblank),
                    "event_field_present": False,
                },
                remediation=(
                    "Obtain the source definition for zero and a separate event indicator "
                    "before time-to-event inference."
                ),
            )
        )

    normalized_headers = [str(column).strip().lower() for column in frame.columns]
    identifier_column_count = sum(
        any(marker in header for marker in DIRECT_IDENTIFIER_MARKERS)
        for header in normalized_headers
    )
    return {
        "schema_version": "1.0",
        "batch_id": batch_id,
        "input_sha256": _sha256(workbook),
        "workbook_row_count": row_count,
        "report_recruited_n": report_recruited_n,
        "report_analyzed_n": report_analyzed_n,
        "workbook_group_counts": group_counts,
        "report_group_counts": sorted_report_groups,
        "gender_counts": gender_counts,
        "metrics": metrics,
        "wear_duration": duration,
        "discomfort_onset": {
            "observed_count": len(onset_nonblank),
            "zero_count": zero_count,
            "positive_count": int(onset_nonblank.gt(0).sum()),
            "event_field_present": event_field_present,
            "formal_time_summary_authorized": not zero_count or event_field_present,
        },
        "quality_issues": issues,
        "input_safety": {
            "direct_identifier_column_count_removed": identifier_column_count,
            "raw_identifier_values_included": False,
            "raw_feedback_included": False,
            "photos_included": False,
        },
    }


def generate_baselines(
    *,
    config_path: Path,
    output_directory: Path,
    approval_status: Literal["pending", "approved"] = "pending",
    reviewer_role: str | None = None,
) -> list[Path]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    source_directory = Path(config["source_directory"])
    output_directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for batch_id, batch in sorted(config["batches"].items()):
        result = build_sanitized_result(
            workbook=source_directory / batch["workbook"],
            batch_id=str(batch_id),
            report_recruited_n=int(batch["report_recruited_n"]),
            report_analyzed_n=int(batch["report_analyzed_n"]),
            report_group_counts={
                str(key): int(value) for key, value in batch["report_group_counts"].items()
            },
        )
        payload = {
            "schema_version": "1.0",
            "human_factors_baseline_approval": {
                "status": approval_status,
                "reviewer_role": reviewer_role,
            },
            "result": result,
        }
        output = output_directory / f"{batch_id}.json"
        output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        written.append(output)
    return written


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate identifier-free historical regression baselines."
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--approval-status", choices=["pending", "approved"], default="pending")
    parser.add_argument("--reviewer-role")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    written = generate_baselines(
        config_path=args.config,
        output_directory=args.output_directory,
        approval_status=args.approval_status,
        reviewer_role=args.reviewer_role,
    )
    print(json.dumps({"written": [str(path) for path in written]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
