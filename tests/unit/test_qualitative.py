import pandas as pd
from earphone_wear.qualitative import aggregate_codes, redact_evidence, validate_code_rows


def test_mentions_and_participants_are_counted_separately() -> None:
    code_rows = pd.DataFrame(
        {
            "participant_id": ["P001", "P001", "P002"],
            "condition_id": ["standard", "motion", "standard"],
            "timepoint_id": ["post", "post", "post"],
            "code": ["tragus_pressure", "tragus_pressure", "tragus_pressure"],
            "code_type": ["fixed", "fixed", "fixed"],
            "confidence": [0.95, 0.90, 0.80],
            "evidence_excerpt": ["耳屏轻微压迫", "运动时耳屏压迫", "左耳屏有压力"],
        }
    )

    summary = aggregate_codes(code_rows)
    row = summary.loc[summary["code"] == "tragus_pressure"].iloc[0]

    assert row["mention_count"] == 3
    assert row["participant_count"] == 2


def test_direct_identifiers_are_redacted_from_evidence() -> None:
    evidence = "姓名：张三，工号 123456，邮箱 person@example.com，反馈耳后压迫。"

    redacted = redact_evidence(evidence)

    assert "张三" not in redacted
    assert "123456" not in redacted
    assert "person@example.com" not in redacted
    assert "耳后压迫" in redacted


def test_invalid_code_type_and_low_confidence_are_disclosed() -> None:
    rows = pd.DataFrame(
        [
            {
                "participant_id": "P001",
                "condition_id": "standard",
                "timepoint_id": "post",
                "code": "novel_theme",
                "code_type": "invented",
                "confidence": 0.40,
                "evidence_excerpt": "新主题",
            }
        ]
    )

    issues = validate_code_rows(rows)

    assert {issue.code for issue in issues} == {
        "QUALITATIVE_CODE_TYPE_INVALID",
        "QUALITATIVE_LOW_CONFIDENCE",
    }
