import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skill" / "SKILL.md"


def test_skill_frontmatter_and_body_are_complete() -> None:
    text = SKILL.read_text(encoding="utf-8")

    assert "TODO" not in text
    assert text.startswith("---\n")
    _, frontmatter, body = text.split("---", 2)
    metadata = yaml.safe_load(frontmatter)
    assert metadata["name"] == "analyze-earphone-wear-test"
    assert "xlsx" in metadata["description"].lower()
    assert "耳机" in metadata["description"]
    assert "人因" in metadata["description"]
    assert len(body.strip()) > 1000


def test_skill_names_all_mandatory_artifacts_and_stop_state() -> None:
    text = SKILL.read_text(encoding="utf-8")
    for token in [
        "resolved_request.yaml",
        "input_completeness.json",
        "data_quality_report.json",
        "analysis_plan.json",
        "decision_trace.json",
        "run_manifest.json",
        "report_pending_review.docx",
        "pending_human_factors_review",
    ]:
        assert token in text
    assert "一次只问一个阻断性问题" in text
    assert "不得自行发明" in text


def test_skill_links_every_required_policy_directly() -> None:
    text = SKILL.read_text(encoding="utf-8")
    references = [
        "references/input-contract.md",
        "references/statistical-policy.md",
        "references/benchmark-policy.md",
        "references/qualitative-codebook.md",
        "references/photo-policy.md",
        "references/report-style.md",
    ]
    for reference in references:
        assert reference in text
        assert (ROOT / "skill" / reference).is_file()


def test_assets_and_synthetic_contract_fixtures_exist() -> None:
    for relative in [
        "skill/assets/earphone-wear-test-input.xlsx",
        "skill/assets/earphone-wear-report-template.docx",
        "skill/assets/resolved-request.example.yaml",
        "tests/fixtures/synthetic/valid-study/request.yaml",
        "tests/fixtures/synthetic/valid-study/analysis_plan.json",
        "tests/fixtures/synthetic/blocking-study/request.yaml",
    ]:
        assert (ROOT / relative).is_file(), relative


def test_cli_help_exposes_governed_commands() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "skill" / "scripts" / "wear_report.py"), "--help"],
        check=True,
        capture_output=True,
        text=True,
    )
    for command in ["validate", "analyze", "release"]:
        assert command in result.stdout


def test_openai_agent_metadata_is_readable_utf8() -> None:
    payload = yaml.safe_load((ROOT / "skill" / "agents" / "openai.yaml").read_text(encoding="utf-8"))
    assert payload["interface"]["display_name"] == "耳机佩戴测试分析与报告"
    assert "$analyze-earphone-wear-test" in payload["interface"]["default_prompt"]


def test_cli_validate_and_analyze_write_auditable_contracts(runtime_path: Path) -> None:
    source = ROOT / "tests" / "fixtures" / "synthetic" / "valid-study"
    output = runtime_path / "analysis"
    script = ROOT / "skill" / "scripts" / "wear_report.py"

    subprocess.run(
        [
            sys.executable,
            str(script),
            "validate",
            "--input",
            str(source),
            "--request",
            str(source / "request.yaml"),
            "--output",
            str(output),
        ],
        check=True,
    )
    subprocess.run(
        [
            sys.executable,
            str(script),
            "analyze",
            "--input",
            str(source),
            "--request",
            str(source / "request.yaml"),
            "--plan",
            str(source / "analysis_plan.json"),
            "--output",
            str(output),
        ],
        check=True,
    )

    for filename in [
        "resolved_request.yaml",
        "input_completeness.json",
        "data_quality_report.json",
        "subject_flow.csv",
        "analysis_plan.json",
        "analysis_results.json",
        "decision_trace.json",
    ]:
        assert (output / filename).is_file(), filename
    results = json.loads((output / "analysis_results.json").read_text(encoding="utf-8"))
    assert results["analyses"][0]["method"] == "welch_t"
    assert results["analyses"][0]["status"] == "complete"
