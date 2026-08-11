"""Atomic, collision-free audit package construction."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class AuditArtifact(BaseModel):
    """A source artifact approved for inclusion in the audit package."""

    model_config = ConfigDict(extra="forbid")

    source: Path
    relative_path: str = Field(min_length=1)
    role: str = Field(min_length=1)
    authorized: bool = True
    contains_direct_identifiers: bool = False

    @field_validator("relative_path")
    @classmethod
    def require_safe_relative_path(cls, value: str) -> str:
        path = Path(value)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("relative_path must stay inside the audit package")
        return path.as_posix()


class RunContext(BaseModel):
    """Frozen metadata and approved artifacts for one analysis run."""

    model_config = ConfigDict(extra="forbid")

    study_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    input_hashes: dict[str, str] = Field(default_factory=dict)
    artifacts: list[AuditArtifact] = Field(default_factory=list)
    skill_version: str = "0.1.0"
    schema_versions: dict[str, str] = Field(
        default_factory=lambda: {"request": "1.0", "manifest": "1.0"}
    )
    random_seeds: dict[str, int] = Field(default_factory=dict)
    gate_decisions: dict[str, str] = Field(default_factory=dict)
    analysis_ids: list[str] = Field(default_factory=list)
    software_versions: dict[str, str] = Field(default_factory=dict)

    @field_validator("input_hashes")
    @classmethod
    def validate_input_hashes(cls, value: dict[str, str]) -> dict[str, str]:
        invalid = [name for name, digest in value.items() if not _HASH_PATTERN.fullmatch(digest)]
        if invalid:
            raise ValueError(f"invalid SHA-256 values for inputs: {invalid}")
        return value


class AuditPackage(BaseModel):
    """Materialized run package returned to the orchestration agent."""

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    root: Path
    manifest_path: Path
    manifest: dict[str, object]


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _safe_component(value: str) -> str:
    component = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-.")
    if not component:
        raise ValueError("study_id and run_id must contain a path-safe character")
    return component


def _next_root(output_root: Path, base_name: str) -> Path:
    candidate = output_root / base_name
    index = 2
    while candidate.exists():
        candidate = output_root / f"{base_name}-{index:02d}"
        index += 1
    return candidate


def _dependency_versions(overrides: dict[str, str]) -> dict[str, str]:
    resolved = {"python": platform.python_version()}
    for distribution in (
        "numpy",
        "pandas",
        "scipy",
        "statsmodels",
        "lifelines",
        "matplotlib",
        "python-docx",
        "pydantic",
    ):
        try:
            resolved[distribution] = version(distribution)
        except PackageNotFoundError:
            resolved[distribution] = "not-installed"
    resolved.update(overrides)
    return dict(sorted(resolved.items()))


def _sanitized_input_hashes(input_hashes: dict[str, str]) -> dict[str, str]:
    """Retain provenance hashes without leaking identifying source filenames."""

    return {
        f"input_{index:03d}": digest
        for index, (_, digest) in enumerate(sorted(input_hashes.items()), start=1)
    }


def build_audit_package(context: RunContext, output_root: Path) -> AuditPackage:
    """Copy authorized artifacts, hash them, and atomically publish a unique run."""

    included = [
        artifact
        for artifact in context.artifacts
        if artifact.authorized and not artifact.contains_direct_identifiers
    ]
    if not included:
        raise ValueError("audit package requires at least one authorized, de-identified artifact")
    missing = [str(artifact.source) for artifact in included if not artifact.source.is_file()]
    if missing:
        raise FileNotFoundError(f"audit artifacts do not exist: {missing}")
    relative_paths = [artifact.relative_path for artifact in included]
    if len(relative_paths) != len(set(relative_paths)):
        raise ValueError("audit artifact relative paths must be unique")

    output_root.mkdir(parents=True, exist_ok=True)
    base_name = f"{_safe_component(context.study_id)}_{_safe_component(context.run_id)}"
    final_root = _next_root(output_root, base_name)
    staging_root = output_root / f".{base_name}.staging-{uuid4().hex}"
    staging_root.mkdir()

    try:
        artifact_entries: list[dict[str, object]] = []
        for artifact in sorted(included, key=lambda item: item.relative_path):
            destination = staging_root / Path(artifact.relative_path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(artifact.source, destination)
            artifact_entries.append(
                {
                    "path": Path(artifact.relative_path).as_posix(),
                    "role": artifact.role,
                    "sha256": _hash(destination),
                    "size_bytes": destination.stat().st_size,
                }
            )

        manifest: dict[str, object] = {
            "schema_version": "1.0",
            "run_id": context.run_id,
            "study_id": context.study_id,
            "created_at": datetime.now(UTC).isoformat(),
            "report_status": "pending_human_factors_review",
            "input_hashes": _sanitized_input_hashes(context.input_hashes),
            "skill_version": context.skill_version,
            "schema_versions": dict(sorted(context.schema_versions.items())),
            "software_versions": _dependency_versions(context.software_versions),
            "random_seeds": dict(sorted(context.random_seeds.items())),
            "gate_decisions": dict(sorted(context.gate_decisions.items())),
            "analysis_ids": sorted(context.analysis_ids),
            "artifacts": artifact_entries,
        }
        staging_manifest = staging_root / "run_manifest.json"
        staging_manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        staging_root.replace(final_root)
    except Exception:
        shutil.rmtree(staging_root, ignore_errors=True)
        raise

    return AuditPackage(
        root=final_root,
        manifest_path=final_root / "run_manifest.json",
        manifest=manifest,
    )
