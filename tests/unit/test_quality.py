import pytest
from earphone_wear.ingest import CanonicalData
from earphone_wear.models import ResolvedRequest
from earphone_wear.quality import build_subject_flow, evaluate_quality


@pytest.fixture
def paired_request() -> ResolvedRequest:
    return ResolvedRequest(
        study_id="quality-test",
        analysis_design="paired",
        comparison_ids=["candidate_vs_reference"],
    )


@pytest.fixture
def photo_request() -> ResolvedRequest:
    return ResolvedRequest(study_id="quality-test", photo_analysis_requested=True)


def test_unknown_pairing_blocks_only_comparison(
    valid_data: CanonicalData, paired_request: ResolvedRequest
) -> None:
    result = evaluate_quality(valid_data, paired_request)

    issue = next(issue for issue in result.issues if issue.code == "PAIRING_KEY_MISSING")
    assert issue.severity == "blocking"
    assert issue.scope == "comparison"
    assert result.run_blocked is False
    assert result.scope_status["comparison:candidate_vs_reference"] == "blocked"
    assert result.scope_status["quantitative"] == "ready"


def test_photo_consent_blocks_photo_only(
    valid_data: CanonicalData, photo_request: ResolvedRequest
) -> None:
    result = evaluate_quality(valid_data, photo_request)

    assert result.scope_status["photo"] == "blocked"
    assert result.scope_status["quantitative"] == "ready"
    assert result.run_blocked is False


def test_subject_flow_reports_counts_without_inventing_reasons(
    valid_data: CanonicalData,
) -> None:
    flow = build_subject_flow(valid_data.participants)

    totals = flow[flow["group_id"] == "all"].set_index("stage")["count"].to_dict()
    assert totals == {
        "recruited": 2,
        "completed": 2,
        "included": 2,
        "excluded": 0,
    }
