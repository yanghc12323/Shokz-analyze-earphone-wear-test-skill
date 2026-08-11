from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from tools.sanitize_regression_results import build_sanitized_result

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "tests" / "regression" / "historical_sources.yaml"


@pytest.fixture
def run_historical_batch() -> Callable[[str], dict[str, object]]:
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    source_directory = Path(config["source_directory"])

    def run(batch_id: str) -> dict[str, object]:
        batch = config["batches"][batch_id]
        workbook = source_directory / batch["workbook"]
        if not workbook.is_file():
            pytest.skip(f"proprietary historical source is unavailable: {workbook.name}")
        return build_sanitized_result(
            workbook=workbook,
            batch_id=batch_id,
            report_recruited_n=int(batch["report_recruited_n"]),
            report_analyzed_n=int(batch["report_analyzed_n"]),
            report_group_counts={
                str(key): int(value) for key, value in batch["report_group_counts"].items()
            },
        )

    return run
