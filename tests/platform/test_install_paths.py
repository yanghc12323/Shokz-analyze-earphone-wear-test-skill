import json
import subprocess
import sys
from pathlib import Path

import pytest

from adapters.install_skill import PlatformName, install, resolve_install_path

SKILL_NAME = "analyze-earphone-wear-test"
ROOT = Path(__file__).resolve().parents[2]


def test_platform_paths_are_distinct(runtime_path: Path) -> None:
    paths = {
        platform: resolve_install_path(platform, runtime_path)
        for platform in ["codex", "claude-code", "gemini-cli"]
    }
    assert len(set(paths.values())) == 3
    assert paths["codex"] == runtime_path / ".agents" / "skills" / SKILL_NAME
    assert paths["claude-code"] == runtime_path / ".claude" / "skills" / SKILL_NAME
    assert paths["gemini-cli"] == runtime_path / ".gemini" / "skills" / SKILL_NAME


def test_dry_run_does_not_write(runtime_path: Path) -> None:
    plan = install(platform="codex", home=runtime_path, dry_run=True)
    assert plan.dry_run is True
    assert not plan.destination.exists()
    assert plan.files


def test_install_records_file_hashes_and_environment(runtime_path: Path) -> None:
    plan = install(platform="claude-code", home=runtime_path, dry_run=False)

    assert (plan.destination / "SKILL.md").is_file()
    manifest_path = plan.destination / ".install-manifest.json"
    environment_path = plan.destination / ".environment-report.json"
    assert manifest_path.is_file()
    assert environment_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["platform"] == "claude-code"
    assert any(item["path"] == "SKILL.md" for item in manifest["files"])
    assert all(len(item["sha256"]) == 64 for item in manifest["files"])


def test_install_refuses_nonmatching_existing_skill(runtime_path: Path) -> None:
    destination = resolve_install_path("gemini-cli", runtime_path)
    destination.mkdir(parents=True)
    (destination / "SKILL.md").write_text("different", encoding="utf-8")

    with pytest.raises(FileExistsError, match="nonmatching"):
        install(platform="gemini-cli", home=runtime_path, dry_run=False)


def test_adapter_cli_defaults_to_dry_run(runtime_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "adapters" / "install_skill.py"),
            "--platform",
            "codex",
            "--home",
            str(runtime_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert not resolve_install_path("codex", runtime_path).exists()


def test_installed_runtimes_produce_equivalent_analysis(runtime_path: Path) -> None:
    source_data = ROOT / "tests" / "fixtures" / "synthetic" / "valid-study"
    results: list[dict[str, object]] = []
    quality: list[dict[str, object]] = []

    platforms: tuple[PlatformName, ...] = ("codex", "claude-code", "gemini-cli")
    for platform in platforms:
        plan = install(platform=platform, home=runtime_path / platform, dry_run=False)
        output = runtime_path / "outputs" / platform
        subprocess.run(
            [
                sys.executable,
                str(plan.destination / "scripts" / "wear_report.py"),
                "analyze",
                "--input",
                str(source_data),
                "--request",
                str(source_data / "request.yaml"),
                "--plan",
                str(source_data / "analysis_plan.json"),
                "--output",
                str(output),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        results.append(
            json.loads((output / "analysis_results.json").read_text(encoding="utf-8"))
        )
        quality.append(
            json.loads((output / "data_quality_report.json").read_text(encoding="utf-8"))
        )

    assert results[0] == results[1] == results[2]
    assert quality[0] == quality[1] == quality[2]
