import pandas as pd
from earphone_wear.photos import validate_photo_observations


def valid_photo_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "photo_id": "PH001",
                "participant_id": "P001",
                "side": "left",
                "timepoint_id": "post",
                "consent_confirmed": True,
                "authorized_for_analysis": True,
                "file_sha256": "a" * 64,
                "image_quality": "adequate",
                "observation_text": "左耳后可见轻微线状压痕。",
            }
        ]
    )


def test_unconsented_photo_is_rejected() -> None:
    photo_rows = valid_photo_rows()
    photo_rows.loc[0, "consent_confirmed"] = False

    issues = validate_photo_observations(photo_rows)

    assert issues[0].code == "PHOTO_CONSENT_MISSING"
    assert issues[0].scope == "photo"


def test_medical_or_causal_photo_claim_is_rejected() -> None:
    photo_rows = valid_photo_rows()
    photo_rows.loc[0, "observation_text"] = "该结构导致神经损伤。"

    issues = validate_photo_observations(photo_rows)
    codes = {issue.code for issue in issues}

    assert "PHOTO_MEDICAL_CLAIM" in codes
    assert "PHOTO_CAUSAL_CLAIM" in codes


def test_complete_observational_photo_row_is_accepted() -> None:
    assert validate_photo_observations(valid_photo_rows()) == []
