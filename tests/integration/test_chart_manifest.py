import hashlib
import json
from pathlib import Path

import pandas as pd
from earphone_wear.charts import distribution_plot, write_chart_manifest


def test_chart_manifest_hashes_recompute_exactly(runtime_path: Path) -> None:
    frame = pd.DataFrame(
        {"participant_id": ["P001", "P002"], "group_id": ["A", "B"], "value": [6, 8]}
    )
    artifact = distribution_plot(frame, metric="comfort", output_dir=runtime_path / "figures")

    manifest_path = write_chart_manifest([artifact], runtime_path / "chart_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = manifest["charts"][0]

    png_path = manifest_path.parent / entry["path"]
    svg_path = manifest_path.parent / entry["svg_path"]
    assert hashlib.sha256(png_path.read_bytes()).hexdigest() == entry["sha256"]
    assert hashlib.sha256(svg_path.read_bytes()).hexdigest() == entry["svg_sha256"]
    assert entry["source_metric"] == "comfort"
    assert entry["sample_count"] == 2
