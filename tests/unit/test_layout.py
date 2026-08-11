from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_required_skill_layout_exists() -> None:
    for relative in [
        "skill/SKILL.md",
        "skill/agents/openai.yaml",
        "skill/scripts/wear_report.py",
        "skill/scripts/earphone_wear/__init__.py",
    ]:
        assert (ROOT / relative).is_file(), relative


def test_local_build_artifacts_are_ignored() -> None:
    ignore_file = ROOT / ".gitignore"

    assert ignore_file.exists()
    ignored_patterns = ignore_file.read_text(encoding="utf-8").splitlines()
    assert ".venv/" in ignored_patterns
    assert "*.egg-info/" in ignored_patterns
    assert ".tmp/" in ignored_patterns
    assert "pytest-cache-files-*/" in ignored_patterns
