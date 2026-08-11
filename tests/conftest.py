import shutil
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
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
