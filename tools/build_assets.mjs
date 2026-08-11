import fs from "node:fs/promises";
import path from "node:path";
import process from "node:process";

import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";


const outputPath = process.argv[2];
if (!outputPath) {
  throw new Error("Usage: node tools/build_assets.mjs OUTPUT.xlsx");
}

const workbook = Workbook.create();
workbook.comments.setSelf({ displayName: "User" });

const HEADER_FILL = "#0B5F6D";
const HEADER_FONT = "#FFFFFF";
const BODY_FILL = "#F5FAFB";
const BORDER = "#B8CED3";

function columnLetter(index) {
  let value = index + 1;
  let result = "";
  while (value > 0) {
    const remainder = (value - 1) % 26;
    result = String.fromCharCode(65 + remainder) + result;
    value = Math.floor((value - 1) / 26);
  }
  return result;
}

function addSheet({ name, headers, rows, descriptions, widths, validations = [] }) {
  const sheet = workbook.worksheets.add(name);
  sheet.showGridLines = false;
  const lastColumn = columnLetter(headers.length - 1);
  const usedRows = Math.max(rows.length + 1, 2);

  sheet.getRange(`A1:${lastColumn}${rows.length + 1}`).values = [headers, ...rows];
  sheet.getRange(`A1:${lastColumn}1`).format = {
    fill: HEADER_FILL,
    font: { bold: true, color: HEADER_FONT },
    verticalAlignment: "center",
    wrapText: true,
    borders: { preset: "outside", style: "medium", color: HEADER_FILL },
  };
  sheet.getRange(`A2:${lastColumn}${usedRows}`).format = {
    fill: BODY_FILL,
    verticalAlignment: "top",
    wrapText: true,
    borders: {
      insideHorizontal: { style: "thin", color: BORDER },
      bottom: { style: "thin", color: BORDER },
    },
  };
  sheet.getRange(`A1:${lastColumn}1`).format.rowHeight = 32;
  sheet.getRange(`A2:${lastColumn}${usedRows}`).format.rowHeight = 24;

  widths.forEach((width, index) => {
    const letter = columnLetter(index);
    sheet.getRange(`${letter}:${letter}`).format.columnWidth = width;
  });

  headers.forEach((header, index) => {
    const cell = sheet.getCell(0, index);
    workbook.comments.addThread(
      { cell },
      descriptions[header] ?? `Field: ${header}`,
    );
  });

  validations.forEach(({ range, values, rule }) => {
    sheet.getRange(range).dataValidation = rule ?? { rule: { type: "list", values } };
  });

  sheet.freezePanes.freezeRows(1);

  return sheet;
}

const studyConfigHeaders = ["config_key", "config_value", "description"];
addSheet({
  name: "study_config",
  headers: studyConfigHeaders,
  rows: [
    ["study_id", "example-earphone-wear-study", "Stable anonymous study identifier"],
    ["study_title", "耳机佩戴舒适性测试", "Human-readable report title"],
    ["schema_version", "1.0", "Input contract version"],
    ["decision_mode", "evidence_only", "evidence_only or pass_fail"],
    ["primary_metric_ids", "overall_comfort", "Comma-separated primary metric IDs"],
    ["planned_wear_duration_min", 120, "Planned observation duration in minutes"],
  ],
  descriptions: {
    config_key: "Stable configuration key defined in the input contract.",
    config_value: "Study-specific value; keep units in the description or dictionary.",
    description: "Plain-language meaning and expected format.",
  },
  widths: [28, 36, 52],
});

const participantHeaders = [
  "participant_id",
  "group_id",
  "sequence_id",
  "sex",
  "age_years",
  "head_circumference_mm",
  "included",
  "completed",
  "exclusion_reason",
];
addSheet({
  name: "participants",
  headers: participantHeaders,
  rows: [
    ["P001", "candidate", "AB", "female", 28, 560, "true", "true", null],
    ["P002", "reference", "BA", "male", 34, 575, null, "true", null],
  ],
  descriptions: {
    participant_id: "Required anonymous participant identifier; never enter a name or employee ID.",
    group_id: "Assigned between-subject group or cohort identifier.",
    sequence_id: "Condition order for crossover/repeated-measures designs; blank if not applicable.",
    sex: "Self-reported category used only when relevant to the approved analysis.",
    age_years: "Age in completed years.",
    head_circumference_mm: "Head circumference in millimetres.",
    included: "Nullable boolean indicating the final analysis population; blank means unresolved, not false.",
    completed: "Nullable boolean indicating completion of the planned protocol.",
    exclusion_reason: "Reason for exclusion; do not infer or overwrite missing reasons.",
  },
  widths: [18, 18, 16, 20, 14, 26, 14, 14, 42],
  validations: [
    { range: "D2:D501", values: ["female", "male", "other", "prefer_not_to_say"] },
    { range: "G2:H501", values: ["true", "false"] },
  ],
});

const measurementHeaders = [
  "measurement_id",
  "participant_id",
  "product_id",
  "condition_id",
  "timepoint_id",
  "side",
  "metric_id",
  "metric_role",
  "value",
  "unit",
  "scale_min",
  "scale_max",
  "scale_direction",
  "wear_duration_min",
  "discomfort_occurred",
  "discomfort_onset_min",
];
addSheet({
  name: "measurements",
  headers: measurementHeaders,
  rows: [
    ["M001", "P001", "candidate", "standard", "post", "bilateral", "overall_comfort", "primary", 4, "score", 1, 5, "higher_is_better", 120, "false", null],
    ["M002", "P002", "reference", "standard", "post", "bilateral", "overall_comfort", "primary", 3, "score", 1, 5, "higher_is_better", 90, "true", 75],
  ],
  descriptions: {
    measurement_id: "Unique row identifier for traceability.",
    participant_id: "Anonymous participant identifier linked to participants.participant_id.",
    product_id: "Stable tested-product identifier.",
    condition_id: "Protocol condition identifier such as standard, glasses, or motion.",
    timepoint_id: "Measurement timepoint identifier.",
    side: "Anatomical side or bilateral aggregation.",
    metric_id: "Stable outcome variable identifier defined in data_dictionary.",
    metric_role: "Predeclared role: primary, secondary, or exploratory.",
    value: "Typed numeric measurement without unit text.",
    unit: "Measurement unit such as score, mm, mg, or min.",
    scale_min: "Minimum valid scale value when applicable.",
    scale_max: "Maximum valid scale value when applicable.",
    scale_direction: "Whether a higher value is better, worse, or direction-neutral.",
    wear_duration_min: "Actual observed wear duration in minutes.",
    discomfort_occurred: "Nullable event indicator; blank is unknown and must not become false.",
    discomfort_onset_min: "Minutes from wear start to first discomfort; blank when not observed or unknown.",
  },
  widths: [18, 18, 18, 18, 16, 16, 24, 16, 12, 12, 14, 14, 22, 22, 24, 24],
  validations: [
    { range: "F2:F2001", values: ["left", "right", "bilateral", "not_applicable"] },
    { range: "H2:H2001", values: ["primary", "secondary", "exploratory"] },
    { range: "M2:M2001", values: ["higher_is_better", "lower_is_better", "neutral"] },
    { range: "O2:O2001", values: ["true", "false"] },
  ],
});

const eventHeaders = [
  "event_id",
  "participant_id",
  "product_id",
  "condition_id",
  "timepoint_id",
  "side",
  "event_type",
  "body_region",
  "event_text",
  "event_time_min",
];
addSheet({
  name: "events_feedback",
  headers: eventHeaders,
  rows: [
    ["E001", "P001", "candidate", "standard", "post", "left", "pressure", "temple", "左侧镜腿附近轻微压迫感", 80],
    ["E002", "P002", "reference", "standard", "post", "right", "stability", "ear", "快走时右侧略有滑动", 45],
  ],
  descriptions: {
    event_id: "Unique feedback/event row identifier.",
    participant_id: "Anonymous participant identifier linked to participants.participant_id.",
    product_id: "Stable tested-product identifier.",
    condition_id: "Protocol condition active when feedback occurred.",
    timepoint_id: "Collection or observation timepoint.",
    side: "Reported anatomical side.",
    event_type: "Optional structured domain code; open coding remains available downstream.",
    body_region: "Participant-reported or observer-recorded body region.",
    event_text: "Verbatim de-identified feedback; remove names, employee IDs, and contact details.",
    event_time_min: "Minutes from wear start when the event was first reported or observed.",
  },
  widths: [16, 18, 18, 18, 16, 14, 20, 20, 52, 20],
  validations: [
    { range: "F2:F2001", values: ["left", "right", "bilateral", "not_applicable"] },
    { range: "G2:G2001", values: ["pressure", "pain", "heat", "stability", "interference", "other"] },
  ],
});

const photoHeaders = [
  "photo_id",
  "participant_id",
  "file_name",
  "side",
  "timepoint_id",
  "consent_confirmed",
  "authorized_for_analysis",
  "anonymization_status",
  "notes",
];
addSheet({
  name: "photo_manifest",
  headers: photoHeaders,
  rows: [
    ["PH001", "P001", "P001_left_post.jpg", "left", "post", "true", "true", "verified", "Example mapping only; no photo is bundled."],
  ],
  descriptions: {
    photo_id: "Unique photo manifest identifier.",
    participant_id: "Anonymous participant identifier linked to participants.participant_id.",
    file_name: "Exact local filename; do not embed unauthorized images in the workbook.",
    side: "Anatomical side shown in the image.",
    timepoint_id: "Protocol timepoint shown in the image.",
    consent_confirmed: "Whether approved photo consent is documented.",
    authorized_for_analysis: "Whether this photo may be analyzed for this run.",
    anonymization_status: "verified, needs_review, or not_anonymized.",
    notes: "Optional non-identifying mapping or quality note.",
  },
  widths: [16, 18, 30, 14, 16, 22, 26, 24, 48],
  validations: [
    { range: "D2:D501", values: ["left", "right", "bilateral", "not_applicable"] },
    { range: "F2:G501", values: ["true", "false"] },
    { range: "H2:H501", values: ["verified", "needs_review", "not_anonymized"] },
  ],
});

const dictionaryHeaders = [
  "sheet_name",
  "field_name",
  "data_type",
  "required",
  "allowed_values_or_range",
  "unit",
  "description",
];
const dictionaryDescriptions = {
  sheet_name: "Worksheet that owns the field.",
  field_name: "Stable machine-readable column name.",
  data_type: "Expected logical type: string, number, boolean, or datetime.",
  required: "Whether the field is unconditionally required by the base input contract.",
  allowed_values_or_range: "Enumerated values or valid numeric range when constrained.",
  unit: "Canonical unit, if applicable.",
  description: "Human-readable semantics and important missing-value rules.",
};

const sheetFields = [
  ["study_config", studyConfigHeaders],
  ["participants", participantHeaders],
  ["measurements", measurementHeaders],
  ["events_feedback", eventHeaders],
  ["photo_manifest", photoHeaders],
];
const booleanFields = new Set(["included", "completed", "discomfort_occurred", "consent_confirmed", "authorized_for_analysis"]);
const numericFields = new Set(["age_years", "head_circumference_mm", "value", "scale_min", "scale_max", "wear_duration_min", "discomfort_onset_min", "event_time_min"]);
const requiredFields = new Set(["config_key", "config_value", "participant_id", "measurement_id", "metric_id", "value", "event_id", "photo_id", "file_name"]);
const dictionaryRows = sheetFields.flatMap(([sheetName, headers]) => headers.map((fieldName) => [
  sheetName,
  fieldName,
  booleanFields.has(fieldName) ? "boolean" : numericFields.has(fieldName) ? "number" : "string",
  requiredFields.has(fieldName),
  booleanFields.has(fieldName) ? "true|false|blank" : null,
  fieldName.endsWith("_min") ? "min" : fieldName.endsWith("_mm") ? "mm" : null,
  ({
    ...dictionaryDescriptions,
    participant_id: "Anonymous participant identifier; direct identifiers are prohibited.",
    included: "Blank means unresolved, never false.",
    discomfort_occurred: "Blank means unknown, never no event.",
  })[fieldName] ?? `See the ${sheetName} header comment for ${fieldName}.`,
]));

addSheet({
  name: "data_dictionary",
  headers: dictionaryHeaders,
  rows: dictionaryRows,
  descriptions: dictionaryDescriptions,
  widths: [22, 30, 16, 14, 34, 14, 62],
});

const measurements = workbook.worksheets.getItem("measurements");
measurements.getRange("I2:I2001").format.numberFormat = "0.00";
measurements.getRange("K2:L2001").format.numberFormat = "0.00";
measurements.getRange("N2:P2001").format.numberFormat = "0.0";
const participants = workbook.worksheets.getItem("participants");
participants.getRange("E2:E501").format.numberFormat = "0";
participants.getRange("F2:F501").format.numberFormat = "0.0";

const sheetSummary = await workbook.inspect({
  kind: "sheet",
  include: "id,name",
  maxChars: 3000,
});
console.log(sheetSummary.ndjson);
const formulaErrors = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 100 },
  summary: "template formula error scan",
});
console.log(formulaErrors.ndjson);

await fs.mkdir(path.dirname(outputPath), { recursive: true });
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputPath);
