import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from docx import Document
from earphone_wear.release import ReviewRecord, compute_package_hash, record_review, release_report


def test_approved_report_is_released_with_provenance(pending_release_package: Path) -> None:
    root = pending_release_package
    pending = root / "report_pending_review.docx"
    record = ReviewRecord(
        reviewer_id="hf-001",
        reviewed_at=datetime(2026, 8, 11, 12, 30, tzinfo=UTC),
        disposition="approved",
        change_summary="通过完整人因复核。",
        reviewed_file_sha256=hashlib.sha256(pending.read_bytes()).hexdigest(),
        package_sha256=compute_package_hash(root),
    )
    record_review(root, pending, record)

    released = release_report(root)

    assert released.name == "report_released.docx"
    text = "\n".join(paragraph.text for paragraph in Document(released).paragraphs)
    assert "待人因工程师审核" not in text
    assert "已通过人因审核" in text
    manifest = json.loads((root / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["report_status"] == "released"
    assert manifest["review_provenance"]["reviewer_id"] == "hf-001"
    assert manifest["release_artifact"]["sha256"] == hashlib.sha256(
        released.read_bytes()
    ).hexdigest()
