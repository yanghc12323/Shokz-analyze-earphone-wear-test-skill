import pandas as pd
from earphone_wear.ingest import CanonicalData
from earphone_wear.models import ResolvedRequest
from earphone_wear.quality import evaluate_quality


def test_named_quality_rules_emit_stable_codes(valid_data: CanonicalData) -> None:
    data = valid_data
    data.participants.loc[0, "exclusion_reason"] = "conflicting reason"
    data.measurements.loc[0, "scale_direction"] = pd.NA
    data.measurements.loc[0, "value"] = 8.0
    data.measurements.loc[0, "discomfort_occurred"] = True
    data.measurements.loc[0, "discomfort_onset_min"] = 150.0
    data.events_feedback = pd.DataFrame(
        [{"event_id": "E001", "participant_id": "UNKNOWN", "event_text": "example"}]
    )
    request = ResolvedRequest(study_id="quality-test", photo_analysis_requested=True)

    result = evaluate_quality(data, request)
    codes = {issue.code for issue in result.issues}

    assert {
        "INCLUSION_EXCLUSION_CONFLICT",
        "SCALE_DIRECTION_UNKNOWN",
        "VALUE_OUT_OF_RANGE",
        "ONSET_AFTER_WEAR_DURATION",
        "FOREIGN_KEY_UNMATCHED",
        "PHOTO_CONSENT_MISSING",
    } <= codes
    assert result.run_blocked is True
