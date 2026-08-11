import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from earphone_wear.release import (
    ReviewRecord,
    compute_package_hash,
    record_review,
    release_report,
    resubmit_for_review,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def approval_record(root: Path) -> ReviewRecord:
    report = root / "report_pending_review.docx"
    return ReviewRecord(
        reviewer_id="hf.engineer@example.com",
        reviewed_at=datetime(2026, 8, 11, 12, 0, tzinfo=UTC),
        disposition="approved",
        change_summary="已核验数据质量、统计方法、证据锚点和报告措辞。",
        reviewed_file_sha256=sha256(report),
        package_sha256=compute_package_hash(root),
    )


def test_unapproved_report_cannot_be_released(pending_release_package: Path) -> None:
    with pytest.raises(ValueError, match="approved"):
        release_report(pending_release_package)


def test_changed_docx_invalidates_approval(pending_release_package: Path) -> None:
    root = pending_release_package
    record_review(root, root / "report_pending_review.docx", approval_record(root))
    reviewed = root / "report_reviewed.docx"
    reviewed.write_bytes(reviewed.read_bytes() + b"changed")

    with pytest.raises(ValueError, match="hash mismatch"):
        release_report(root)


def test_changed_analysis_invalidates_approval(pending_release_package: Path) -> None:
    root = pending_release_package
    record_review(root, root / "report_pending_review.docx", approval_record(root))
    (root / "analysis_results.json").write_text('{"estimate": 9.9}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="package hash mismatch"):
        release_report(root)


def test_changes_requested_can_return_to_pending(pending_release_package: Path) -> None:
    root = pending_release_package
    report = root / "report_pending_review.docx"
    changes = approval_record(root).model_copy(
        update={"disposition": "changes_requested", "change_summary": "补充局限性说明。"}
    )
    record_review(root, report, changes)

    with pytest.raises(ValueError, match="approved"):
        release_report(root)
    resubmit_for_review(root, change_summary="已补充局限性说明。")

    manifest = json.loads((root / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["report_status"] == "pending_human_factors_review"
