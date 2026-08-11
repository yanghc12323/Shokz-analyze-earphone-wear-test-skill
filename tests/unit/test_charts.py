from pathlib import Path

import pandas as pd
from earphone_wear.charts import (
    categorical_incidence_plot,
    distribution_plot,
    paired_change_plot,
)


def continuous_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "participant_id": ["P001", "P002", "P003", "P004"],
            "group_id": ["A", "A", "B", "B"],
            "value": [6.0, 8.0, 5.0, 7.0],
        }
    )


def test_distribution_plot_has_complete_metadata(runtime_path: Path) -> None:
    frame = continuous_frame()

    artifact = distribution_plot(
        frame,
        metric="comfort",
        output_dir=runtime_path,
        unit="score",
        scale_min=1,
        scale_max=10,
    )

    assert artifact.path.exists()
    assert artifact.svg_path.exists()
    assert artifact.sample_count == len(frame)
    assert artifact.scale_min == 1
    assert artifact.scale_max == 10
    assert len(artifact.sha256) == 64
    assert "n=4" in artifact.caption


def test_distribution_plot_is_deterministic(runtime_path: Path) -> None:
    first = distribution_plot(
        continuous_frame(), metric="comfort", output_dir=runtime_path / "first"
    )
    second = distribution_plot(
        continuous_frame(), metric="comfort", output_dir=runtime_path / "second"
    )

    assert first.sha256 == second.sha256
    assert first.svg_sha256 == second.svg_sha256


def test_paired_plot_counts_only_complete_pairs(runtime_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "participant_id": ["P001", "P001", "P002", "P002", "P003"],
            "condition_id": ["A", "B", "A", "B", "A"],
            "value": [5.0, 7.0, 6.0, 6.5, 4.0],
        }
    )

    artifact = paired_change_plot(
        frame,
        metric="comfort",
        condition_order=("A", "B"),
        output_dir=runtime_path,
    )

    assert artifact.sample_count == 2
    assert "2 complete pairs" in artifact.caption


def test_categorical_plot_uses_participant_incidence(runtime_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "participant_id": ["P001", "P001", "P002"],
            "group_id": ["A", "A", "A"],
            "event": ["slip", "slip", "pressure"],
        }
    )

    artifact = categorical_incidence_plot(
        frame, category_field="event", metric="wear_event", output_dir=runtime_path
    )

    assert artifact.sample_count == 2
    assert "unique participants" in artifact.caption
