from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from earphone_wear.config import load_resolved_request
from earphone_wear.models import AnalysisPlan, InputCompleteness, QualityIssue, RunManifest
from pydantic import ValidationError


@contextmanager
def request_file(contents: str) -> Iterator[Path]:
    path = Path(__file__).with_name(f".runtime-{uuid4().hex}.yaml")
    path.write_text(contents, encoding="utf-8")
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def test_pass_fail_requires_threshold_source() -> None:
    contents = "schema_version: '1.0'\nstudy_id: s1\ndecision_mode: pass_fail\n"

    with request_file(contents) as path, pytest.raises(ValueError, match="pass_threshold"):
        load_resolved_request(path)


def test_descriptive_request_does_not_require_threshold() -> None:
    contents = "schema_version: '1.0'\nstudy_id: s1\ndecision_mode: evidence_only\n"

    with request_file(contents) as path:
        assert load_resolved_request(path).study_id == "s1"


def test_pass_threshold_requires_source_version() -> None:
    contents = """schema_version: '1.0'
study_id: s1
decision_mode: pass_fail
pass_threshold:
  kind: pass_threshold
  metric_id: overall_comfort
  operator: ge
  value: 4
  source: team-standard
"""

    with request_file(contents) as path, pytest.raises(ValueError, match="version"):
        load_resolved_request(path)


def test_machine_readable_contracts_have_schema_version() -> None:
    objects = [
        InputCompleteness(study_id="s1"),
        QualityIssue(
            code="MISSING_OPTIONAL_FIELD",
            severity="info",
            scope="run",
            message="Optional field was not supplied.",
        ),
        AnalysisPlan(study_id="s1"),
        RunManifest(run_id="r1", study_id="s1"),
    ]

    assert {obj.model_dump()["schema_version"] for obj in objects} == {"1.0"}


def test_quality_issue_rejects_unknown_severity() -> None:
    with pytest.raises(ValidationError):
        QualityIssue(
            code="BAD_LEVEL",
            severity="critical",
            scope="run",
            message="Unsupported severity.",
        )
