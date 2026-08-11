import hashlib
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
from docx import Document
from earphone_wear.ingest import CanonicalData


@pytest.fixture
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture
def valid_data() -> CanonicalData:
    return CanonicalData(
        study_config=pd.DataFrame(
            [{"config_key": "study_id", "config_value": "quality-test"}]
        ),
        participants=pd.DataFrame(
            {
                "participant_id": ["P001", "P002"],
                "group_id": ["candidate", "reference"],
                "included": pd.array([True, True], dtype="boolean"),
                "completed": pd.array([True, True], dtype="boolean"),
                "exclusion_reason": [pd.NA, pd.NA],
            }
        ),
        measurements=pd.DataFrame(
            {
                "measurement_id": ["M001", "M002"],
                "participant_id": ["P001", "P002"],
                "product_id": ["candidate", "reference"],
                "metric_id": ["overall_comfort", "overall_comfort"],
                "value": [4.0, 3.0],
                "scale_min": [1.0, 1.0],
                "scale_max": [5.0, 5.0],
                "scale_direction": ["higher_is_better", "higher_is_better"],
                "wear_duration_min": [120.0, 120.0],
                "discomfort_occurred": pd.array([False, False], dtype="boolean"),
                "discomfort_onset_min": [pd.NA, pd.NA],
            }
        ),
        events_feedback=pd.DataFrame(
            columns=["event_id", "participant_id", "event_text"]
        ),
        photo_manifest=pd.DataFrame(
            {
                "photo_id": ["PH001"],
                "participant_id": ["P001"],
                "file_name": ["P001_left_post.jpg"],
                "side": ["left"],
                "timepoint_id": ["post"],
                "consent_confirmed": pd.array([False], dtype="boolean"),
                "authorized_for_analysis": pd.array([True], dtype="boolean"),
            }
        ),
        data_dictionary=pd.DataFrame(),
        input_hash_manifest={"input.xlsx": "a" * 64},
    )


@pytest.fixture
def runtime_path() -> Iterator[Path]:
    """Provide a sandbox-safe test directory without Windows chmod side effects."""

    root = Path(__file__).resolve().parents[1] / ".tmp" / "tests" / uuid4().hex
    root.mkdir(parents=True)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def pending_release_package(runtime_path: Path) -> Path:
    root = runtime_path / "run"
    root.mkdir()
    report = root / "report_pending_review.docx"
    document = Document()
    document.add_paragraph("待人因工程师审核")
    document.sections[0].header.paragraphs[0].text = "耳机佩戴测试 | 待人因工程师审核"
    document.save(report)
    analysis = root / "analysis_results.json"
    analysis.write_text('{"estimate": 1.2}\n', encoding="utf-8")

    def sha256(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    manifest = {
        "schema_version": "1.0",
        "study_id": "wear-release",
        "run_id": "run-001",
        "report_status": "pending_human_factors_review",
        "skill_version": "0.1.0",
        "artifacts": [
            {
                "path": report.name,
                "role": "pending_report",
                "sha256": sha256(report),
                "size_bytes": report.stat().st_size,
            },
            {
                "path": analysis.name,
                "role": "analysis_results",
                "sha256": sha256(analysis),
                "size_bytes": analysis.stat().st_size,
            },
        ],
    }
    (root / "run_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return root
