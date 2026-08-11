import json
from pathlib import Path

from earphone_wear.audit import AuditArtifact, RunContext, build_audit_package


def make_context(runtime_path: Path) -> RunContext:
    source = runtime_path / "analysis_results.json"
    source.write_text('{"estimate": 1.2}\n', encoding="utf-8")
    return RunContext(
        study_id="wear-001",
        run_id="20260811T120000Z",
        input_hashes={"employee_name_张三.xlsx": "a" * 64},
        artifacts=[
            AuditArtifact(
                source=source,
                relative_path="tables/analysis_results.json",
                role="analysis_results",
            )
        ],
        random_seeds={"bootstrap": 20260811},
        gate_decisions={"quantitative": "allowed", "photo": "not_requested"},
        analysis_ids=["comfort_welch"],
    )


def test_manifest_excludes_direct_identifiers(runtime_path: Path) -> None:
    package = build_audit_package(make_context(runtime_path), runtime_path / "runs")
    text = package.manifest_path.read_text(encoding="utf-8")

    assert "employee_name" not in text
    assert "张三" not in text
    assert package.manifest["report_status"] == "pending_human_factors_review"
    assert json.loads(text)["input_hashes"] == {"input_001": "a" * 64}


def test_existing_run_is_not_overwritten(runtime_path: Path) -> None:
    context = make_context(runtime_path)

    first = build_audit_package(context, runtime_path / "runs")
    second = build_audit_package(context, runtime_path / "runs")

    assert first.root != second.root
    assert first.root.name == "wear-001_20260811T120000Z"
    assert second.root.name == "wear-001_20260811T120000Z-02"


def test_direct_identifier_artifact_is_excluded(runtime_path: Path) -> None:
    context = make_context(runtime_path)
    direct_id_source = runtime_path / "participants_with_names.csv"
    direct_id_source.write_text("employee_name\n张三\n", encoding="utf-8")
    context.artifacts.append(
        AuditArtifact(
            source=direct_id_source,
            relative_path="data/participants.csv",
            role="cleaned_data",
            contains_direct_identifiers=True,
        )
    )

    package = build_audit_package(context, runtime_path / "runs")

    assert not (package.root / "data" / "participants.csv").exists()
    assert all(entry["path"] != "data/participants.csv" for entry in package.manifest["artifacts"])
