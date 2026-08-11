from pathlib import Path

import pandas as pd
from earphone_wear.ingest import ingest_workbook
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "skill" / "assets" / "earphone-wear-test-input.xlsx"
EXPECTED_SHEETS = [
    "study_config",
    "participants",
    "measurements",
    "events_feedback",
    "photo_manifest",
    "data_dictionary",
]


def test_template_has_six_machine_readable_sheets_and_no_formulas() -> None:
    workbook = load_workbook(TEMPLATE, data_only=False)

    assert workbook.sheetnames == EXPECTED_SHEETS
    assert all(sheet.freeze_panes == "A2" for sheet in workbook.worksheets)
    assert not any(
        cell.data_type == "f"
        for sheet in workbook.worksheets
        for row in sheet.iter_rows()
        for cell in row
    )


def test_template_explains_fields_and_validates_categories() -> None:
    workbook = load_workbook(TEMPLATE, data_only=False)

    for sheet in workbook.worksheets:
        populated_headers = [cell for cell in sheet[1] if cell.value is not None]
        assert populated_headers
        assert all(cell.comment is not None for cell in populated_headers)

    for sheet_name in ["participants", "measurements", "events_feedback", "photo_manifest"]:
        assert len(workbook[sheet_name].data_validations.dataValidation) > 0


def test_template_ingests_to_canonical_data_without_collapsing_blank_boolean() -> None:
    data = ingest_workbook(TEMPLATE)

    assert data.participants["participant_id"].is_unique
    assert pd.isna(data.participants.loc[1, "included"])
    assert data.input_hash_manifest[TEMPLATE.name]
