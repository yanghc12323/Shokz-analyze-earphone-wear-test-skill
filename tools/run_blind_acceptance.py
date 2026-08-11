"""One-shot 0806 blind acceptance guarded by a verified rule freeze."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.freeze_acceptance import verify_freeze_manifest
from tools.sanitize_regression_results import build_sanitized_result


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_blind_acceptance(
    *,
    workbook: Path,
    freeze_manifest: Path,
    repo_root: Path,
    output: Path,
) -> dict[str, object]:
    """Verify the frozen rules before opening and analyzing the unseen workbook."""

    if output.exists():
        raise FileExistsError(f"blind acceptance output already exists: {output}")
    freeze = verify_freeze_manifest(freeze_manifest, repo_root=repo_root)
    if not workbook.name.startswith("0806"):
        raise ValueError("blind acceptance requires the reserved 0806 workbook")
    result = build_sanitized_result(
        workbook=workbook,
        batch_id="0806",
        report_recruited_n=None,
        report_analyzed_n=None,
        report_group_counts=None,
        allow_blind_after_freeze=True,
    )
    raw_issues = result["quality_issues"]
    if not isinstance(raw_issues, list) or not all(
        isinstance(issue, dict) for issue in raw_issues
    ):
        raise TypeError("sanitized result quality_issues must be a list of objects")
    issue_codes = sorted(str(issue["code"]) for issue in raw_issues)
    payload: dict[str, object] = {
        "schema_version": "1.0",
        "acceptance_kind": "one_shot_blind_0806",
        "frozen_rule_set_sha256": freeze["rule_set_sha256"],
        "input_sha256": result["input_sha256"],
        "gate_results": {
            "quantitative_descriptive": "ready",
            "discomfort_time_inference": (
                "blocked" if "DISCOMFORT_ZERO_AMBIGUOUS" in issue_codes else "ready"
            ),
            "issue_codes": issue_codes,
        },
        "analysis_plan": {
            "metric_summaries": "execute",
            "time_to_event": (
                "do_not_execute"
                if "DISCOMFORT_ZERO_AMBIGUOUS" in issue_codes
                else "eligible_for_planning"
            ),
            "formal_pass_fail": "not_authorized_without_versioned_threshold",
        },
        "artifact_hashes": {
            "source_input": result["input_sha256"],
            "freeze_manifest": _sha256(freeze_manifest),
        },
        "result": result,
        "human_review_disposition": {
            "status": "pending",
            "reviewer_role": "human_factors_engineer",
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the frozen 0806 blind acceptance once.")
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--freeze-manifest", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    result = run_blind_acceptance(
        workbook=args.workbook,
        freeze_manifest=args.freeze_manifest,
        repo_root=args.repo_root,
        output=args.output,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
