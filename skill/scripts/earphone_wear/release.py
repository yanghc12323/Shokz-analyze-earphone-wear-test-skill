"""Human-review state machine and hash-locked report release."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Literal

import yaml
from docx import Document
from docx.document import Document as DocumentObject
from docx.table import _Cell
from docx.text.paragraph import Paragraph
from pydantic import BaseModel, ConfigDict, Field, field_validator

from earphone_wear.report import PENDING_STATUS

APPROVED_STATUS = "已通过人因审核"
MUTABLE_MANIFEST_FIELDS = {
    "report_status",
    "review_provenance",
    "release_artifact",
    "resubmission_history",
}
LIFECYCLE_FILES = {
    "run_manifest.json",
    "review_record.yaml",
    "report_reviewed.docx",
    "report_released.docx",
}
ALLOWED_TRANSITIONS = {
    "analysis_blocked": {"pending_human_factors_review"},
    "pending_human_factors_review": {"changes_requested", "approved"},
    "changes_requested": {"pending_human_factors_review"},
    "approved": {"released"},
    "released": set(),
}


class ReviewRecord(BaseModel):
    """Signed human disposition bound to exact document and package hashes."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    reviewer_id: str = Field(min_length=1)
    reviewed_at: datetime
    disposition: Literal["approved", "changes_requested"]
    change_summary: str = Field(min_length=1)
    reviewed_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    package_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("reviewed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must include a timezone")
        return value


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_path(root: Path) -> Path:
    path = root / "run_manifest.json"
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def _read_manifest(root: Path) -> dict[str, object]:
    payload = json.loads(_manifest_path(root).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("run_manifest.json must contain an object")
    return payload


def _write_manifest(root: Path, manifest: dict[str, object]) -> None:
    temporary = root / ".run_manifest.json.tmp"
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(_manifest_path(root))


def _transition(manifest: dict[str, object], target: str) -> None:
    current = str(manifest.get("report_status", ""))
    if target not in ALLOWED_TRANSITIONS.get(current, set()):
        raise ValueError(f"invalid report state transition: {current!r} -> {target!r}")
    manifest["report_status"] = target


def compute_package_hash(root: Path) -> str:
    """Hash immutable manifest fields and every non-lifecycle package file."""

    root = root.resolve()
    manifest = _read_manifest(root)
    immutable_manifest = {
        key: value for key, value in manifest.items() if key not in MUTABLE_MANIFEST_FIELDS
    }
    files: list[dict[str, str]] = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative in LIFECYCLE_FILES or Path(relative).name.startswith("~$"):
            continue
        files.append({"path": relative, "sha256": _sha256(path)})
    canonical = {"manifest": immutable_manifest, "files": files}
    serialized = json.dumps(
        canonical, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _verify_manifest_artifacts(root: Path, manifest: dict[str, object]) -> None:
    artifacts = manifest.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise TypeError("manifest artifacts must be a list")
    for entry in artifacts:
        if not isinstance(entry, dict):
            raise TypeError("manifest artifact entry must be an object")
        relative_path = str(entry.get("path", ""))
        expected = str(entry.get("sha256", ""))
        artifact = root / relative_path
        if not artifact.is_file() or _sha256(artifact) != expected:
            raise ValueError(f"artifact hash mismatch: {relative_path}")


def record_review(root: Path, reviewed_docx: Path, record: ReviewRecord) -> Path:
    """Record a human disposition after verifying the exact package and DOCX."""

    root = root.resolve()
    reviewed_docx = reviewed_docx.resolve()
    manifest = _read_manifest(root)
    if manifest.get("report_status") != "pending_human_factors_review":
        raise ValueError("only a pending report can receive a review disposition")
    package_hash = compute_package_hash(root)
    if package_hash != record.package_sha256:
        raise ValueError("package hash mismatch before review was recorded")
    if not reviewed_docx.is_file() or _sha256(reviewed_docx) != record.reviewed_file_sha256:
        raise ValueError("reviewed file hash mismatch")
    _verify_manifest_artifacts(root, manifest)

    reviewed_copy = root / "report_reviewed.docx"
    if reviewed_docx != reviewed_copy:
        shutil.copy2(reviewed_docx, reviewed_copy)
    record_path = root / "review_record.yaml"
    record_payload = record.model_dump(mode="json")
    record_path.write_text(
        yaml.safe_dump(record_payload, allow_unicode=True, sort_keys=True),
        encoding="utf-8",
    )
    _transition(manifest, record.disposition)
    manifest["review_provenance"] = {
        **record_payload,
        "review_record_sha256": _sha256(record_path),
    }
    _write_manifest(root, manifest)
    return record_path


def resubmit_for_review(root: Path, *, change_summary: str) -> None:
    """Return a changes-requested package to pending after documented edits."""

    if not change_summary.strip():
        raise ValueError("resubmission change_summary is required")
    root = root.resolve()
    manifest = _read_manifest(root)
    _transition(manifest, "pending_human_factors_review")
    history = manifest.setdefault("resubmission_history", [])
    if not isinstance(history, list):
        raise TypeError("resubmission_history must be a list")
    history.append({"change_summary": change_summary})
    manifest.pop("review_provenance", None)
    _write_manifest(root, manifest)


def _iter_cell_paragraphs(cell: _Cell) -> list[Paragraph]:
    paragraphs = list(cell.paragraphs)
    for table in cell.tables:
        for row in table.rows:
            for nested_cell in row.cells:
                paragraphs.extend(_iter_cell_paragraphs(nested_cell))
    return paragraphs


def _all_paragraphs(document: DocumentObject) -> list[Paragraph]:
    paragraphs = list(document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                paragraphs.extend(_iter_cell_paragraphs(cell))
    for section in document.sections:
        paragraphs.extend(section.header.paragraphs)
        paragraphs.extend(section.footer.paragraphs)
        for table in section.header.tables:
            for row in table.rows:
                for cell in row.cells:
                    paragraphs.extend(_iter_cell_paragraphs(cell))
        for table in section.footer.tables:
            for row in table.rows:
                for cell in row.cells:
                    paragraphs.extend(_iter_cell_paragraphs(cell))
    return paragraphs


def _replace_pending_markings(source: Path, destination: Path) -> None:
    document = Document(str(source))
    for paragraph in _all_paragraphs(document):
        original = paragraph.text
        replacement = original.replace(PENDING_STATUS, APPROVED_STATUS).replace(
            "本报告不得作为已批准或已发布结论使用",
            "审核记录与发布哈希见审计包",
        )
        if replacement != original:
            paragraph.text = replacement
    document.core_properties.subject = APPROVED_STATUS
    document.save(str(destination))


def release_report(root: Path) -> Path:
    """Release only an unchanged package with an approved, hash-matched review."""

    root = root.resolve()
    manifest = _read_manifest(root)
    if manifest.get("report_status") != "approved":
        raise ValueError("report must be approved before release")
    review_path = root / "review_record.yaml"
    reviewed_path = root / "report_reviewed.docx"
    if not review_path.is_file() or not reviewed_path.is_file():
        raise ValueError("approved review record and reviewed DOCX are required")
    record = ReviewRecord.model_validate(yaml.safe_load(review_path.read_text(encoding="utf-8")))
    if record.disposition != "approved":
        raise ValueError("review disposition is not approved")
    if _sha256(reviewed_path) != record.reviewed_file_sha256:
        raise ValueError("reviewed file hash mismatch")
    if compute_package_hash(root) != record.package_sha256:
        raise ValueError("package hash mismatch after approval")
    _verify_manifest_artifacts(root, manifest)

    provenance = manifest.get("review_provenance")
    if not isinstance(provenance, dict):
        raise TypeError("review provenance is missing")
    if provenance.get("review_record_sha256") != _sha256(review_path):
        raise ValueError("review record hash mismatch")

    released = root / "report_released.docx"
    staging = root / ".report_released.docx.tmp"
    _replace_pending_markings(reviewed_path, staging)
    staging.replace(released)
    _transition(manifest, "released")
    manifest["release_artifact"] = {
        "path": released.name,
        "role": "released_report",
        "sha256": _sha256(released),
        "size_bytes": released.stat().st_size,
    }
    _write_manifest(root, manifest)
    return released
