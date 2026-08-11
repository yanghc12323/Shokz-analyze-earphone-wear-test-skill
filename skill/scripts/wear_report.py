"""Governed command-line entry point for earphone wear-test analyses."""

from __future__ import annotations

import json
from argparse import ArgumentParser, Namespace
from pathlib import Path

import yaml
from earphone_wear.config import load_resolved_request
from earphone_wear.ingest import CanonicalData, ingest_workbook
from earphone_wear.models import AnalysisPlan, ResolvedRequest
from earphone_wear.plan import PlanContext, validate_analysis_plan
from earphone_wear.quality import QualityEvaluation, evaluate_quality
from earphone_wear.release import release_report
from earphone_wear.statistics import run_comparison


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _write_yaml(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def _quality_payload(evaluation: QualityEvaluation) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "run_blocked": evaluation.gate.run_blocked,
        "scope_status": dict(sorted(evaluation.gate.scope_status.items())),
        "issues": [issue.model_dump(mode="json") for issue in evaluation.issues],
    }


def _validation_trace(
    request: ResolvedRequest, data: CanonicalData, evaluation: QualityEvaluation
) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "study_id": request.study_id,
        "events": [
            {
                "step": "input_resolution",
                "decision": "accepted_versioned_request",
                "decision_mode": request.decision_mode,
                "analysis_design": request.analysis_design,
            },
            {
                "step": "ingestion",
                "decision": "canonicalized_and_deidentified",
                "source_count": len(data.input_hash_manifest),
            },
            {
                "step": "quality_gate",
                "decision": "blocked" if evaluation.gate.run_blocked else "scope_governed",
                "scope_status": dict(sorted(evaluation.gate.scope_status.items())),
                "issue_codes": sorted({issue.code for issue in evaluation.issues}),
            },
        ],
    }


def _run_validation(
    input_path: Path, request_path: Path, output: Path
) -> tuple[ResolvedRequest, CanonicalData, QualityEvaluation, dict[str, object]]:
    request = load_resolved_request(request_path)
    data = ingest_workbook(input_path)
    evaluation = evaluate_quality(data, request)
    output.mkdir(parents=True, exist_ok=True)

    _write_yaml(output / "resolved_request.yaml", request.model_dump(mode="json"))
    _write_json(
        output / "input_completeness.json",
        evaluation.completeness.model_dump(mode="json"),
    )
    _write_json(output / "data_quality_report.json", _quality_payload(evaluation))
    evaluation.subject_flow.to_csv(output / "subject_flow.csv", index=False, encoding="utf-8-sig")
    trace = _validation_trace(request, data, evaluation)
    _write_json(output / "decision_trace.json", trace)
    return request, data, evaluation, trace


def _validate_command(args: Namespace) -> int:
    request, _, evaluation, _ = _run_validation(args.input, args.request, args.output)
    print(
        json.dumps(
            {
                "study_id": request.study_id,
                "run_blocked": evaluation.gate.run_blocked,
                "output": str(args.output.resolve()),
            },
            ensure_ascii=False,
        )
    )
    return 0


def _analyze_command(args: Namespace) -> int:
    request, data, evaluation, trace = _run_validation(
        args.input, args.request, args.output
    )
    plan_payload = json.loads(args.plan.read_text(encoding="utf-8"))
    plan = AnalysisPlan.model_validate(plan_payload)
    validated = validate_analysis_plan(
        plan, PlanContext(request=request, data=data, gate=evaluation.gate)
    )
    _write_json(args.output / "analysis_plan.json", validated.model_dump(mode="json"))

    results = [
        run_comparison(spec, data.measurements).model_dump(mode="json")
        for spec in validated.analyses
    ]
    _write_json(
        args.output / "analysis_results.json",
        {"schema_version": "1.0", "study_id": request.study_id, "analyses": results},
    )
    events = trace["events"]
    if not isinstance(events, list):
        raise TypeError("decision trace events must be a list")
    events.append(
        {
            "step": "analysis_plan",
            "decision": "validated_and_executed",
            "analyses": [
                {
                    "analysis_id": spec.analysis_id,
                    "method": spec.method,
                    "selection_rationale": spec.selection_rationale,
                    "diagnostics_considered": spec.diagnostics_considered,
                    "rejected_alternatives": [
                        item.model_dump(mode="json") for item in spec.rejected_alternatives
                    ],
                }
                for spec in validated.analyses
            ],
        }
    )
    _write_json(args.output / "decision_trace.json", trace)
    print(
        json.dumps(
            {
                "study_id": request.study_id,
                "analyses": len(results),
                "output": str(args.output.resolve()),
            },
            ensure_ascii=False,
        )
    )
    return 0


def _release_command(args: Namespace) -> int:
    released = release_report(args.package)
    print(json.dumps({"released_report": str(released.resolve())}, ensure_ascii=False))
    return 0


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="wear-report",
        description="Validate, analyze, and release governed earphone wear-test reports.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="resolve inputs and run quality gates")
    validate.add_argument("--input", type=Path, required=True, help="XLSX file or CSV directory")
    validate.add_argument("--request", type=Path, required=True, help="resolved request YAML")
    validate.add_argument("--output", type=Path, required=True, help="analysis workspace")
    validate.set_defaults(handler=_validate_command)

    analyze = subparsers.add_parser("analyze", help="validate and execute a frozen analysis plan")
    analyze.add_argument("--input", type=Path, required=True, help="XLSX file or CSV directory")
    analyze.add_argument("--request", type=Path, required=True, help="resolved request YAML")
    analyze.add_argument("--plan", type=Path, required=True, help="analysis plan JSON")
    analyze.add_argument("--output", type=Path, required=True, help="analysis workspace")
    analyze.set_defaults(handler=_analyze_command)

    release = subparsers.add_parser("release", help="release an unchanged, human-approved package")
    release.add_argument("--package", type=Path, required=True, help="audit package directory")
    release.set_defaults(handler=_release_command)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
