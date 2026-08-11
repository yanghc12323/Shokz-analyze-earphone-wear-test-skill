"""Safe, dry-run-first installer for supported Agent Skill hosts."""

from __future__ import annotations

import hashlib
import json
import os
import platform as host_platform
import shutil
import sys
from argparse import ArgumentParser
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict

PlatformName = Literal["codex", "claude-code", "gemini-cli"]
SUPPORTED_PLATFORMS: tuple[PlatformName, ...] = ("codex", "claude-code", "gemini-cli")
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "skill"
LOCK_FILE = ROOT / "requirements.lock"


class EnvironmentReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    platform: PlatformName
    python: dict[str, object]
    locked_dependencies: dict[str, object]
    fonts: dict[str, object]
    filesystem: dict[str, object]
    docx_generator: dict[str, object]
    full_page_renderer: dict[str, object]
    notes: list[str]


class InstallPlan(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    platform: PlatformName
    source: Path
    destination: Path
    dry_run: bool
    files: list[dict[str, str]]
    environment: EnvironmentReport
    activation_hint: str
    discovery_check: str


def _adapter(platform: PlatformName) -> dict[str, str]:
    path = Path(__file__).with_name(platform) / "adapter.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("platform") != platform:
        raise ValueError(f"invalid adapter configuration: {path}")
    return {str(key): str(value) for key, value in payload.items()}


def resolve_install_path(platform: PlatformName, home: Path) -> Path:
    """Return the documented user-scoped discovery path without creating it."""

    config = _adapter(platform)
    return home / Path(config["user_relative_path"])


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_files(source: Path) -> list[Path]:
    if not (source / "SKILL.md").is_file():
        raise FileNotFoundError(f"canonical Skill is missing SKILL.md: {source}")
    return sorted(
        path
        for path in source.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.suffix.lower() not in {".pyc", ".pyo"}
        and path.name not in {".DS_Store", ".install-manifest.json", ".environment-report.json"}
    )


def _file_entries(source: Path) -> list[dict[str, str]]:
    return [
        {"path": path.relative_to(source).as_posix(), "sha256": _sha256(path)}
        for path in _source_files(source)
    ]


def _lock_names() -> list[str]:
    if not LOCK_FILE.is_file():
        return []
    names: list[str] = []
    for raw_line in LOCK_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "--")):
            continue
        name = line.split("==", 1)[0].split("[", 1)[0].strip()
        if name and all(character.isalnum() or character in "-_." for character in name):
            names.append(name)
    return sorted(set(names))


def _dependency_report() -> dict[str, object]:
    packages: dict[str, str] = {}
    missing: list[str] = []
    for distribution in _lock_names():
        try:
            packages[distribution] = version(distribution)
        except PackageNotFoundError:
            missing.append(distribution)
    return {
        "lock_file_present": LOCK_FILE.is_file(),
        "installed_versions": dict(sorted(packages.items())),
        "missing": sorted(missing),
        "ready": LOCK_FILE.is_file() and not missing,
    }


def _font_report() -> dict[str, object]:
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [windows_fonts / "msyh.ttc", windows_fonts / "msyhbd.ttc"]
    microsoft_yahei = any(path.is_file() for path in candidates)
    return {
        "required_east_asia_font": "Microsoft YaHei",
        "microsoft_yahei_available": microsoft_yahei,
        "fallback_policy": "Report generation may proceed, but rendering QA must disclose substitution.",
    }


def preflight(platform: PlatformName, home: Path) -> EnvironmentReport:
    """Inspect runtime capabilities without installing packages or writing files."""

    dependency_report = _dependency_report()
    python_supported = (3, 11) <= sys.version_info[:2] < (3, 13)
    destination = resolve_install_path(platform, home)
    nearest = destination
    while not nearest.exists() and nearest != nearest.parent:
        nearest = nearest.parent
    renderers = {
        "libreoffice": shutil.which("soffice") or shutil.which("libreoffice"),
        "pdftoppm": shutil.which("pdftoppm"),
        "word_com_candidate": host_platform.system() == "Windows",
    }
    renderer_ready = bool(
        renderers["libreoffice"]
        or (renderers["word_com_candidate"] and renderers["pdftoppm"])
    )
    missing = dependency_report["missing"]
    if not isinstance(missing, list):
        raise TypeError("dependency report missing list must be a list")
    return EnvironmentReport(
        platform=platform,
        python={
            "version": host_platform.python_version(),
            "supported": python_supported,
            "required": ">=3.11,<3.13",
            "executable": sys.executable,
        },
        locked_dependencies=dependency_report,
        fonts=_font_report(),
        filesystem={
            "destination": str(destination),
            "nearest_existing_parent": str(nearest),
            "parent_writable": nearest.exists() and os.access(nearest, os.W_OK),
        },
        docx_generator={
            "python_docx_available": "python-docx" not in missing,
            "report_module_present": (
                DEFAULT_SOURCE / "scripts" / "earphone_wear" / "report.py"
            ).is_file(),
        },
        full_page_renderer={"available": renderer_ready, "candidates": renderers},
        notes=[
            "Preflight is read-only and never installs dependencies.",
            "The installer never changes shell profiles or host settings.",
        ],
    )


def _matches_existing(destination: Path, files: list[dict[str, str]]) -> bool:
    expected_paths = {entry["path"] for entry in files}
    for entry in files:
        path = destination / entry["path"]
        if not path.is_file() or _sha256(path) != entry["sha256"]:
            return False
    unexpected = [
        path
        for path in destination.rglob("*")
        if path.is_file()
        and path.name not in {".install-manifest.json", ".environment-report.json"}
        and path.relative_to(destination).as_posix() not in expected_paths
    ]
    return not unexpected


def install(
    *,
    platform: PlatformName,
    home: Path,
    dry_run: bool = True,
    source: Path = DEFAULT_SOURCE,
) -> InstallPlan:
    """Plan or copy the canonical Skill; never overwrite a divergent installation."""

    source = source.resolve()
    destination = resolve_install_path(platform, home)
    config = _adapter(platform)
    files = _file_entries(source)
    environment = preflight(platform, home)
    plan = InstallPlan(
        platform=platform,
        source=source,
        destination=destination,
        dry_run=dry_run,
        files=files,
        environment=environment,
        activation_hint=config["activation_hint"],
        discovery_check=config["discovery_check"],
    )
    if destination.exists() and not _matches_existing(destination, files):
        raise FileExistsError(f"refusing to overwrite nonmatching Skill: {destination}")
    if dry_run or destination.exists():
        return plan

    destination.mkdir(parents=True)
    for entry in files:
        source_file = source / entry["path"]
        destination_file = destination / entry["path"]
        destination_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, destination_file)
    manifest = {
        "schema_version": "1.0",
        "platform": platform,
        "skill_name": config["skill_name"],
        "files": files,
        "uninstall_policy": "Remove only files whose SHA-256 still matches this manifest.",
    }
    (destination / ".install-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (destination / ".environment-report.json").write_text(
        environment.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return plan


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(
        description="Dry-run-first installer for the earphone wear-test Agent Skill."
    )
    parser.add_argument("--platform", choices=SUPPORTED_PLATFORMS, required=True)
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="copy the Skill after preflight; omitted means dry-run only",
    )
    parser.add_argument(
        "--preflight-only",
        action="store_true",
        help="print the environment report without planning a copy",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    platform = cast(PlatformName, args.platform)
    if args.preflight_only:
        print(preflight(platform, args.home).model_dump_json(indent=2))
        return 0
    plan = install(
        platform=platform,
        home=args.home,
        source=args.source,
        dry_run=not args.apply,
    )
    print(plan.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
