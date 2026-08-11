from pathlib import Path

import pandas as pd
import pytest
from earphone_wear.ingest import ingest_workbook, strip_direct_identifier_columns

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"


def test_duplicate_participant_id_is_rejected() -> None:
    source = FIXTURE_ROOT / "duplicate_participants"

    with pytest.raises(ValueError, match="duplicate participant_id"):
        ingest_workbook(source)


def test_direct_identifier_columns_are_removed() -> None:
    frame = pd.DataFrame(
        {
            "participant_id": ["P001"],
            "name": ["Example Person"],
            "employee_id": ["001234"],
            "overall_comfort": [4],
        }
    )

    cleaned = strip_direct_identifier_columns(frame)

    assert list(cleaned.columns) == ["participant_id", "overall_comfort"]
