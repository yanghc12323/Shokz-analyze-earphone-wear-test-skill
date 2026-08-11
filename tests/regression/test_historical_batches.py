import json
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = ROOT / "tests" / "regression" / "expected"
BATCHES = ("0408", "0508", "0604", "0624", "0703", "0714", "0729")


def _issue_codes(result: dict[str, object]) -> set[str]:
    issues = result["quality_issues"]
    assert isinstance(issues, list)
    return {str(issue["code"]) for issue in issues}


def test_known_sample_scope_issues_are_detected(
    run_historical_batch: Callable[[str], dict[str, object]],
) -> None:
    for batch in ["0604", "0624", "0703", "0714"]:
        result = run_historical_batch(batch)
        assert "SAMPLE_FLOW_MISMATCH" in _issue_codes(result)


def test_ambiguous_discomfort_zero_is_never_silently_timed(
    run_historical_batch: Callable[[str], dict[str, object]],
) -> None:
    result = run_historical_batch("0408")
    assert "DISCOMFORT_ZERO_AMBIGUOUS" in _issue_codes(result)
    onset = result["discomfort_onset"]
    assert isinstance(onset, dict)
    assert onset["formal_time_summary_authorized"] is False


@pytest.mark.parametrize("batch_id", BATCHES)
def test_recomputed_result_matches_approved_baseline(
    batch_id: str,
    run_historical_batch: Callable[[str], dict[str, object]],
) -> None:
    expected_path = EXPECTED / f"{batch_id}.json"
    assert expected_path.is_file(), f"baseline is not frozen: {batch_id}"
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    assert expected["human_factors_baseline_approval"]["status"] == "approved"
    assert run_historical_batch(batch_id) == expected["result"]


def test_sanitized_results_never_contain_raw_identifiers_or_feedback(
    run_historical_batch: Callable[[str], dict[str, object]],
) -> None:
    serialized = json.dumps(run_historical_batch("0408"), ensure_ascii=False)
    for forbidden in ["您的姓名", "IP地址", "verbatim_text", "图片和附件"]:
        assert forbidden not in serialized
