"""Canonical ingestion for the standard workbook or equivalent CSV directory."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

EXPECTED_SHEETS = (
    "study_config",
    "participants",
    "measurements",
    "events_feedback",
    "photo_manifest",
    "data_dictionary",
)

DIRECT_IDENTIFIER_COLUMNS = frozenset(
    {
        "name",
        "full_name",
        "participant_name",
        "employee_id",
        "employee_number",
        "email",
        "email_address",
        "phone",
        "phone_number",
        "ip_address",
        "device_id",
        "account_id",
        "wechat_id",
    }
)

BOOLEAN_COLUMNS = frozenset(
    {
        "included",
        "completed",
        "discomfort_occurred",
        "consent_confirmed",
        "authorized_for_analysis",
        "required",
    }
)

TRUE_VALUES = frozenset({"true", "1", "1.0", "yes", "y", "是"})
FALSE_VALUES = frozenset({"false", "0", "0.0", "no", "n", "否"})


@dataclass(slots=True)
class CanonicalData:
    """Direct-identifier-free tables used by downstream deterministic analysis."""

    study_config: pd.DataFrame
    participants: pd.DataFrame
    measurements: pd.DataFrame
    events_feedback: pd.DataFrame
    photo_manifest: pd.DataFrame
    data_dictionary: pd.DataFrame
    input_hash_manifest: dict[str, str]


def normalize_column_name(value: object) -> str:
    normalized = str(value).strip().lower()
    normalized = re.sub(r"[^0-9a-zA-Z_]+", "_", normalized)
    return re.sub(r"_+", "_", normalized).strip("_")


def strip_direct_identifier_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a copy without known direct-identifier fields."""

    keep = [column for column in frame.columns if column not in DIRECT_IDENTIFIER_COLUMNS]
    return frame.loc[:, keep].copy()


def _parse_nullable_boolean(series: pd.Series, column: str) -> pd.Series:
    def parse(value: object) -> object:
        is_missing = (
            value is None
            or value is pd.NA
            or value is pd.NaT
            or (isinstance(value, float) and math.isnan(value))
        )
        if is_missing or (isinstance(value, str) and not value.strip()):
            return pd.NA
        normalized = str(value).strip().lower()
        if normalized in TRUE_VALUES:
            return True
        if normalized in FALSE_VALUES:
            return False
        raise ValueError(f"invalid boolean value in {column}: {value!r}")

    return series.map(parse).astype("boolean")


def _normalize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    normalized.columns = [normalize_column_name(column) for column in frame.columns]
    if len(set(normalized.columns)) != len(normalized.columns):
        raise ValueError("duplicate columns after normalization")
    normalized = strip_direct_identifier_columns(normalized)
    for column in normalized.columns.intersection(list(BOOLEAN_COLUMNS)):
        normalized[column] = _parse_nullable_boolean(normalized[column], column)
    return normalized


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_tables(path: Path) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    if path.is_dir():
        missing = [name for name in EXPECTED_SHEETS if not (path / f"{name}.csv").is_file()]
        if missing:
            raise ValueError(f"missing CSV tables: {', '.join(missing)}")
        tables = {
            name: pd.read_csv(path / f"{name}.csv", keep_default_na=True)
            for name in EXPECTED_SHEETS
        }
        hashes = {f"{name}.csv": _sha256(path / f"{name}.csv") for name in EXPECTED_SHEETS}
        return tables, hashes

    if path.suffix.lower() != ".xlsx":
        raise ValueError("input must be an .xlsx workbook or a directory of standard CSV files")
    if not path.is_file():
        raise ValueError(f"input does not exist: {path}")

    workbook = pd.ExcelFile(path, engine="openpyxl")
    missing = [name for name in EXPECTED_SHEETS if name not in workbook.sheet_names]
    if missing:
        raise ValueError(f"missing workbook sheets: {', '.join(missing)}")
    unexpected = [str(name) for name in workbook.sheet_names if name not in EXPECTED_SHEETS]
    if unexpected:
        raise ValueError(f"unexpected workbook sheets: {', '.join(unexpected)}")
    tables = {
        name: pd.read_excel(workbook, sheet_name=name, keep_default_na=True)
        for name in EXPECTED_SHEETS
    }
    return tables, {path.name: _sha256(path)}


def _nonblank_strings(series: pd.Series) -> pd.Series:
    strings = series.astype("string").str.strip()
    return strings[strings.notna() & strings.ne("")]


def _validate_relationships(tables: dict[str, pd.DataFrame]) -> None:
    participants = tables["participants"]
    if "participant_id" not in participants.columns:
        raise ValueError("participants table requires participant_id")

    participant_ids = _nonblank_strings(participants["participant_id"])
    if participant_ids.duplicated().any():
        duplicates = sorted(participant_ids[participant_ids.duplicated(keep=False)].unique())
        raise ValueError(f"duplicate participant_id: {', '.join(duplicates)}")

    known = set(participant_ids)
    for table_name in ("measurements", "events_feedback", "photo_manifest"):
        frame = tables[table_name]
        if "participant_id" not in frame.columns:
            continue
        referenced = set(_nonblank_strings(frame["participant_id"]))
        unmatched = sorted(referenced - known)
        if unmatched:
            raise ValueError(
                f"unmatched participant_id in {table_name}: {', '.join(unmatched)}"
            )


def ingest_workbook(path: Path) -> CanonicalData:
    """Load, normalize, de-identify, hash, and validate a standard input source."""

    tables, hashes = _read_tables(Path(path))
    normalized = {name: _normalize_frame(frame) for name, frame in tables.items()}
    _validate_relationships(normalized)
    return CanonicalData(
        study_config=normalized["study_config"],
        participants=normalized["participants"],
        measurements=normalized["measurements"],
        events_feedback=normalized["events_feedback"],
        photo_manifest=normalized["photo_manifest"],
        data_dictionary=normalized["data_dictionary"],
        input_hash_manifest=hashes,
    )
