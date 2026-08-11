from pathlib import Path

from adapters.install_skill import preflight


def test_preflight_is_read_only_and_reports_required_capabilities(runtime_path: Path) -> None:
    report = preflight(platform="codex", home=runtime_path)

    assert report.platform == "codex"
    assert report.python["supported"] in {True, False}
    assert "locked_dependencies" in report.model_dump()
    assert "fonts" in report.model_dump()
    assert "docx_generator" in report.model_dump()
    assert "full_page_renderer" in report.model_dump()
    assert "filesystem" in report.model_dump()
    assert list(runtime_path.iterdir()) == []
