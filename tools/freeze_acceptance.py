"""Freeze human-approved regression baselines and executable analysis rules."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import cast

REQUIRED_BATCHES = ("0408", "0508", "0604", "0624", "0703", "0714", "0729")
INVENTORY_PATTERNS = (
    "pyproject.toml",
    "requirements.lock",
    "skill/SKILL.md",
    "skill/agents/*.yaml",
    "skill/scripts/**/*.py",
    "skill/references/*.md",
    "skill/assets/resolved-request.example.yaml",
    "skill/assets/earphone-wear-report-template.docx",
    "skill/assets/earphone-wear-test-input.xlsx",
    "adapters/**/*.py",
    "adapters/**/*.yaml",
    "tools/*.py",
    "tests/regression/*.py",
    "tests/regression/historical_sources.yaml",
    "tests/regression/expected/*.json",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _approved_baselines(repo_root: Path) -> None:
    expected = repo_root / "tests" / "regression" / "expected"
    for batch_id in REQUIRED_BATCHES:
        path = expected / f"{batch_id}.json"
        if not path.is_file():
            raise ValueError(f"baseline is missing: {batch_id}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        approval = payload.get("human_factors_baseline_approval", {})
        if not isinstance(approval, dict) or approval.get("status") != "approved":
            raise ValueError(f"baseline is not human-approved: {batch_id}")
        if not str(approval.get("reviewer_role", "")).strip():
            raise ValueError(f"approved baseline has no reviewer role: {batch_id}")


def _inventory(repo_root: Path) -> list[dict[str, str]]:
    files: set[Path] = set()
    for pattern in INVENTORY_PATTERNS:
        files.update(path for path in repo_root.glob(pattern) if path.is_file())
    entries = [
        {
            "path": path.relative_to(repo_root).as_posix(),
            "sha256": _sha256(path),
        }
        for path in sorted(files)
    ]
    if not entries:
        raise ValueError("freeze inventory is empty")
    return entries


def _rule_set_hash(entries: list[dict[str, str]]) -> str:
    serialized = json.dumps(
        entries, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def build_freeze_manifest(*, repo_root: Path, output: Path) -> dict[str, object]:
    """Write a deterministic manifest only after all seven baselines are approved."""

    repo_root = repo_root.resolve()
    output = output.resolve()
    _approved_baselines(repo_root)
    entries = _inventory(repo_root)
    manifest: dict[str, object] = {
        "schema_version": "1.0",
        "freeze_state": "frozen_for_blind_acceptance",
        "required_historical_batches": list(REQUIRED_BATCHES),
        "numeric_tolerance": {"rtol": 1e-8, "atol": 1e-10},
        "files": entries,
        "rule_set_sha256": _rule_set_hash(entries),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_freeze_manifest(
    manifest_path: Path, *, repo_root: Path
) -> dict[str, object]:
    """Verify every frozen path and the canonical combined rules hash."""

    manifest_path = manifest_path.resolve()
    repo_root = repo_root.resolve()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("freeze manifest must contain an object")
    expected_rule_hash = payload.get("rule_set_sha256")
    if not isinstance(expected_rule_hash, str) or len(expected_rule_hash) != 64:
        raise ValueError("freeze manifest rule_set_sha256 is invalid")
    raw_entries = payload.get("files")
    if not isinstance(raw_entries, list) or not raw_entries:
        raise ValueError("freeze manifest files are invalid")
    entries: list[dict[str, str]] = []
    for raw_entry in raw_entries:
        if not isinstance(raw_entry, dict):
            raise TypeError("freeze manifest file entry is invalid")
        relative = Path(str(raw_entry.get("path", "")))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("freeze manifest contains an unsafe path")
        expected_hash = str(raw_entry.get("sha256", ""))
        path = repo_root / relative
        if not path.is_file() or _sha256(path) != expected_hash:
            raise ValueError(f"freeze file hash mismatch: {relative.as_posix()}")
        entries.append({"path": relative.as_posix(), "sha256": expected_hash})
    if _rule_set_hash(entries) != expected_rule_hash:
        raise ValueError("freeze manifest combined hash mismatch")
    return cast(dict[str, object], payload)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Freeze approved analysis rules.")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    manifest = build_freeze_manifest(repo_root=args.repo_root, output=args.output)
    print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
