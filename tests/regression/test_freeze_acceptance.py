import json
from pathlib import Path

import pytest

from tools.freeze_acceptance import build_freeze_manifest, verify_freeze_manifest
from tools.run_blind_acceptance import run_blind_acceptance

ROOT = Path(__file__).resolve().parents[2]


def _write(path: Path, content: str = "fixture") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _approved_fake_repo(root: Path) -> None:
    _write(root / "pyproject.toml")
    _write(root / "requirements.lock")
    _write(root / "skill" / "SKILL.md")
    _write(root / "skill" / "scripts" / "engine.py")
    _write(root / "skill" / "references" / "policy.md")
    _write(root / "skill" / "assets" / "earphone-wear-report-template.docx")
    _write(root / "skill" / "assets" / "earphone-wear-test-input.xlsx")
    _write(root / "adapters" / "install_skill.py")
    for batch_id in ["0408", "0508", "0604", "0624", "0703", "0714", "0729"]:
        payload = {
            "human_factors_baseline_approval": {
                "status": "approved",
                "reviewer_role": "human_factors_engineer",
            }
        }
        _write(
            root / "tests" / "regression" / "expected" / f"{batch_id}.json",
            json.dumps(payload),
        )


def test_freeze_refuses_pending_historical_baselines(runtime_path: Path) -> None:
    fake_repo = runtime_path / "pending-repo"
    _approved_fake_repo(fake_repo)
    pending = fake_repo / "tests" / "regression" / "expected" / "0408.json"
    payload = json.loads(pending.read_text(encoding="utf-8"))
    payload["human_factors_baseline_approval"]["status"] = "pending"
    pending.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="not human-approved"):
        build_freeze_manifest(
            repo_root=fake_repo,
            output=runtime_path / "freeze-manifest.json",
        )


def test_freeze_manifest_is_hash_verifiable(runtime_path: Path) -> None:
    fake_repo = runtime_path / "fake-repo"
    _approved_fake_repo(fake_repo)
    manifest_path = fake_repo / "tests" / "regression" / "freeze-manifest.json"

    manifest = build_freeze_manifest(repo_root=fake_repo, output=manifest_path)

    assert len(manifest["rule_set_sha256"]) == 64
    assert verify_freeze_manifest(manifest_path, repo_root=fake_repo) == manifest
    (fake_repo / "skill" / "SKILL.md").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        verify_freeze_manifest(manifest_path, repo_root=fake_repo)


def test_blind_runner_verifies_freeze_before_reading_workbook(runtime_path: Path) -> None:
    workbook = runtime_path / "0806doing长时佩戴测试数据及可视化.xlsx"
    workbook.write_bytes(b"not an xlsx")
    manifest = runtime_path / "freeze-manifest.json"
    manifest.write_text('{"rule_set_sha256": "invalid", "files": []}', encoding="utf-8")

    with pytest.raises(ValueError, match="freeze"):
        run_blind_acceptance(
            workbook=workbook,
            freeze_manifest=manifest,
            repo_root=ROOT,
            output=runtime_path / "blind-result.json",
        )
    assert not (runtime_path / "blind-result.json").exists()
