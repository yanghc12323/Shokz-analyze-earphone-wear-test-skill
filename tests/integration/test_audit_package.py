import hashlib
from pathlib import Path

from earphone_wear.audit import AuditArtifact, RunContext, build_audit_package


def test_every_manifest_artifact_hash_recomputes(runtime_path: Path) -> None:
    table = runtime_path / "descriptive.csv"
    table.write_text("group,n,mean\nA,3,6.7\n", encoding="utf-8")
    figure = runtime_path / "comfort.png"
    figure.write_bytes(b"deterministic image placeholder")
    context = RunContext(
        study_id="wear-002",
        run_id="fixed-run",
        input_hashes={"source.xlsx": "b" * 64},
        artifacts=[
            AuditArtifact(
                source=table,
                relative_path="tables/descriptive.csv",
                role="descriptive_statistics",
            ),
            AuditArtifact(
                source=figure,
                relative_path="figures/comfort.png",
                role="report_figure",
            ),
        ],
    )

    package = build_audit_package(context, runtime_path / "runs")

    for entry in package.manifest["artifacts"]:
        artifact_path = package.root / str(entry["path"])
        assert artifact_path.exists()
        assert hashlib.sha256(artifact_path.read_bytes()).hexdigest() == entry["sha256"]
    assert not list((runtime_path / "runs").glob(".*.staging-*"))
