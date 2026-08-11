"""Pending-review DOCX template and report generation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table, _Cell, _Row
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from pydantic import BaseModel, ConfigDict, Field

PENDING_STATUS = "待人因工程师审核"
DEFAULT_TEMPLATE = Path(__file__).resolve().parents[2] / "assets" / "earphone-wear-report-template.docx"
CONTENT_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
REPORT_FIGURE_WIDTH_IN = 4.8
FONT_LATIN = "Calibri"
FONT_EAST_ASIA = "Microsoft YaHei"
NAVY = "0B2545"
BLUE = "2E74B5"
MUTED = "667085"
LIGHT_GRAY = "F2F4F7"
CAUTION_FILL = "FFF4CE"


class EvidenceBlock(BaseModel):
    """A report statement with an explicit epistemic role and evidence anchor."""

    model_config = ConfigDict(extra="forbid")

    block_type: Literal["fact", "inference", "engineering_interpretation", "recommendation"]
    text: str = Field(min_length=1)
    evidence_anchor: str = Field(min_length=1)


class ReportFigure(BaseModel):
    """A report image that must match an authorized manifest path."""

    model_config = ConfigDict(extra="forbid")

    source: Path
    manifest_path: str = Field(min_length=1)
    caption: str = Field(min_length=1)
    kind: Literal["figure", "photo"] = "figure"


class ReportContext(BaseModel):
    """Structured content contract consumed by the DOCX renderer."""

    model_config = ConfigDict(extra="forbid")

    study_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    report_date: str = Field(default_factory=lambda: datetime.now(UTC).date().isoformat())
    request_summary: str | None = None
    method_summary: list[str] = Field(default_factory=list)
    executive_summary: list[EvidenceBlock] = Field(default_factory=list)
    quality_issues: list[str] = Field(default_factory=list)
    subject_flow: list[dict[str, object]] = Field(default_factory=list)
    quantitative_results: list[EvidenceBlock] = Field(default_factory=list)
    qualitative_results: list[EvidenceBlock] = Field(default_factory=list)
    photo_observations: list[EvidenceBlock] = Field(default_factory=list)
    integrated_judgement: list[EvidenceBlock] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    recommendations: list[EvidenceBlock] = Field(default_factory=list)
    figures: list[ReportFigure] = Field(default_factory=list)
    manifest_artifact_paths: set[str] = Field(default_factory=set)


_BLOCK_STYLES = {
    "fact": ("Evidence Fact", "事实", "E8F1F8", "1F4D78"),
    "inference": ("Evidence Inference", "统计推断", "EEF6F2", "276749"),
    "engineering_interpretation": (
        "Engineering Interpretation",
        "工程解释",
        "FFF8E6",
        "7A5A00",
    ),
    "recommendation": ("Evidence Recommendation", "建议", "F3EFF8", "6941C6"),
}


def _set_font(run: Run, *, name: str = FONT_LATIN) -> None:
    run.font.name = name
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:ascii"), name)
    fonts.set(qn("w:hAnsi"), name)
    fonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)


def _set_cell_margins(
    cell: _Cell,
    *,
    top: int = 80,
    start: int = 120,
    bottom: int = 80,
    end: int = 120,
) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = margins.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _shade_cell(cell: _Cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)


def _set_table_geometry(table: Table, widths_dxa: list[int], *, indent_dxa: int = TABLE_INDENT_DXA) -> None:
    if sum(widths_dxa) != CONTENT_WIDTH_DXA:
        raise ValueError("table column widths must total 9360 DXA")
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    for tag, attributes in (
        ("w:tblW", {"w:w": str(CONTENT_WIDTH_DXA), "w:type": "dxa"}),
        ("w:tblInd", {"w:w": str(indent_dxa), "w:type": "dxa"}),
        ("w:tblLayout", {"w:type": "fixed"}),
    ):
        element = tbl_pr.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            tbl_pr.append(element)
        for key, value in attributes.items():
            element.set(qn(key), value)

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(width))
        grid.append(column)

    for row in table.rows:
        for cell, width in zip(row.cells, widths_dxa, strict=True):
            cell.width = Inches(width / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tc_width = cell._tc.get_or_add_tcPr().get_or_add_tcW()
            tc_width.set(qn("w:w"), str(width))
            tc_width.set(qn("w:type"), "dxa")
            _set_cell_margins(cell)


def _set_repeat_table_header(row: _Row) -> None:
    row_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    row_pr.append(header)


def _set_paragraph_box(paragraph: Paragraph, *, fill: str, border: str) -> None:
    properties = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    properties.append(shading)
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "18")
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), border)
    borders.append(left)
    properties.append(borders)


def _add_page_field(paragraph: Paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for node in (begin, instruction, separate, text, end):
        run._r.append(node)


def _apply_styles(document: DocumentObject) -> None:
    styles = document.styles
    normal = styles["Normal"]
    normal.font.name = FONT_LATIN
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string("222222")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for name, size, color, before, after in (
        ("Title", 24, NAVY, 0, 8),
        ("Subtitle", 12, MUTED, 0, 14),
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, "1F4D78", 8, 4),
    ):
        style = styles[name]
        style.font.name = FONT_LATIN
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    for style_name, _, _, _ in _BLOCK_STYLES.values():
        if style_name not in styles:
            style = styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
        else:
            style = styles[style_name]
        style.base_style = normal
        style.font.name = FONT_LATIN
        style.font.size = Pt(10.5)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
        style.paragraph_format.left_indent = Inches(0.12)
        style.paragraph_format.right_indent = Inches(0.08)
        style.paragraph_format.space_before = Pt(3)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_together = True

    list_style = styles["List Bullet"]
    list_style.font.name = FONT_LATIN
    list_style.font.size = Pt(11)
    list_style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
    list_style.paragraph_format.left_indent = Inches(0.5)
    list_style.paragraph_format.first_line_indent = Inches(-0.25)
    list_style.paragraph_format.space_after = Pt(8)
    list_style.paragraph_format.line_spacing = 1.167


def _configure_sections(document: DocumentObject) -> None:
    for section in document.sections:
        section.start_type = WD_SECTION.NEW_PAGE
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.top_margin = Inches(1)
        section.right_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.header_distance = Inches(0.492)
        section.footer_distance = Inches(0.492)

        header = section.header
        header_paragraph = header.paragraphs[0]
        header_paragraph.text = "耳机佩戴测试 | " + PENDING_STATUS
        header_paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        header_paragraph.paragraph_format.space_after = Pt(0)
        for run in header_paragraph.runs:
            _set_font(run)
            run.font.size = Pt(8.5)
            run.font.color.rgb = RGBColor.from_string(MUTED)

        footer = section.footer
        footer_paragraph = footer.paragraphs[0]
        footer_paragraph.text = PENDING_STATUS + "  |  第 "
        footer_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_page_field(footer_paragraph)
        footer_paragraph.add_run(" 页")
        for run in footer_paragraph.runs:
            _set_font(run)
            run.font.size = Pt(8.5)
            run.font.color.rgb = RGBColor.from_string(MUTED)


def build_report_template(path: Path) -> Path:
    """Create the governed pending-review report template."""

    path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    _apply_styles(document)
    _configure_sections(document)
    document.core_properties.title = "耳机佩戴测试报告模板"
    document.core_properties.subject = "待人因工程师审核的分析报告"
    document.core_properties.author = "Earphone Wear Test Skill"
    document.save(str(path))
    return path


def _clear_body(document: DocumentObject) -> None:
    body = document._element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)


def _add_banner(document: DocumentObject) -> None:
    table = document.add_table(rows=1, cols=1)
    _set_table_geometry(table, [CONTENT_WIDTH_DXA])
    cell = table.cell(0, 0)
    _shade_cell(cell, CAUTION_FILL)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run(PENDING_STATUS + "：本报告不得作为已批准或已发布结论使用")
    _set_font(run)
    run.bold = True
    run.font.color.rgb = RGBColor.from_string("7A5A00")


def _add_metadata(document: DocumentObject, context: ReportContext) -> None:
    table = document.add_table(rows=4, cols=2)
    _set_table_geometry(table, [1800, 7560])
    rows = (
        ("研究编号", context.study_id),
        ("报告日期", context.report_date),
        ("报告状态", PENDING_STATUS),
        ("研究目标", context.objective),
    )
    for row, (label, value) in zip(table.rows, rows, strict=True):
        _shade_cell(row.cells[0], LIGHT_GRAY)
        label_run = row.cells[0].paragraphs[0].add_run(label)
        _set_font(label_run)
        label_run.bold = True
        value_run = row.cells[1].paragraphs[0].add_run(value)
        _set_font(value_run)


def _add_evidence_blocks(document: DocumentObject, blocks: list[EvidenceBlock]) -> None:
    if not blocks:
        document.add_paragraph("本次运行未提供该部分的可报告证据。")
        return
    for block in blocks:
        style_name, label, fill, border = _BLOCK_STYLES[block.block_type]
        paragraph = document.add_paragraph(style=style_name)
        _set_paragraph_box(paragraph, fill=fill, border=border)
        label_run = paragraph.add_run(f"[{label}] ")
        _set_font(label_run)
        label_run.bold = True
        text_run = paragraph.add_run(block.text)
        _set_font(text_run)
        anchor_run = paragraph.add_run(f"\n证据锚点：{block.evidence_anchor}")
        _set_font(anchor_run)
        anchor_run.italic = True
        anchor_run.font.size = Pt(8.5)
        anchor_run.font.color.rgb = RGBColor.from_string(MUTED)


def _add_bullets(document: DocumentObject, items: list[str], *, empty_text: str) -> None:
    if not items:
        document.add_paragraph(empty_text)
        return
    for item in items:
        paragraph = document.add_paragraph(style="List Bullet")
        run = paragraph.add_run(item)
        _set_font(run)


def _add_subject_flow(document: DocumentObject, rows: list[dict[str, object]]) -> None:
    if not rows:
        document.add_paragraph("未提供可核验的受试者流信息。")
        return
    columns = list(rows[0])
    if len(columns) != 2 or any(list(row) != columns for row in rows):
        raise ValueError("subject_flow rows must share exactly two ordered columns")
    table = document.add_table(rows=1, cols=2)
    _set_table_geometry(table, [6000, 3360])
    _set_repeat_table_header(table.rows[0])
    for cell, heading in zip(table.rows[0].cells, columns, strict=True):
        _shade_cell(cell, LIGHT_GRAY)
        run = cell.paragraphs[0].add_run(str(heading))
        _set_font(run)
        run.bold = True
    for source_row in rows:
        cells = table.add_row().cells
        for cell, column in zip(cells, columns, strict=True):
            run = cell.paragraphs[0].add_run(str(source_row[column]))
            _set_font(run)
    _set_table_geometry(table, [6000, 3360])


def _add_authorized_figures(document: DocumentObject, context: ReportContext) -> None:
    authorized = context.manifest_artifact_paths
    figure_number = 1
    for figure in context.figures:
        if figure.manifest_path not in authorized or not figure.source.is_file():
            continue
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.keep_with_next = True
        run = paragraph.add_run()
        run.add_picture(str(figure.source), width=Inches(REPORT_FIGURE_WIDTH_IN))
        caption = document.add_paragraph(style="Caption")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.keep_with_next = False
        caption_run = caption.add_run(f"图 {figure_number}  {figure.caption}")
        _set_font(caption_run)
        figure_number += 1


def build_pending_report(
    context: ReportContext,
    path: Path,
    *,
    template_path: Path = DEFAULT_TEMPLATE,
) -> Path:
    """Render a report that cannot be mistaken for an approved deliverable."""

    if not template_path.is_file():
        build_report_template(template_path)
    document = Document(str(template_path))
    _clear_body(document)
    _apply_styles(document)
    _configure_sections(document)

    title = document.add_paragraph(style="Title")
    title_run = title.add_run(context.title)
    _set_font(title_run)
    subtitle = document.add_paragraph(style="Subtitle")
    subtitle_run = subtitle.add_run("耳机佩戴测试分析报告 | 自动生成草案")
    _set_font(subtitle_run)
    _add_banner(document)
    document.add_paragraph()
    _add_metadata(document, context)

    document.add_heading("执行摘要", level=1)
    _add_evidence_blocks(document, context.executive_summary)

    document.add_heading("研究目标与范围", level=1)
    document.add_paragraph(context.objective)
    if context.request_summary:
        document.add_paragraph(context.request_summary)

    document.add_heading("方法与数据", level=1)
    _add_bullets(document, context.method_summary, empty_text="方法信息未结构化提供，需审核人补充。")

    document.add_heading("受试者流", level=1)
    _add_subject_flow(document, context.subject_flow)

    document.add_heading("数据质量", level=1)
    _add_bullets(document, context.quality_issues, empty_text="未记录数据质量问题。")

    document.add_heading("量化结果", level=1)
    _add_evidence_blocks(document, context.quantitative_results)
    _add_authorized_figures(document, context)

    document.add_heading("定性结果", level=1)
    _add_evidence_blocks(document, context.qualitative_results)

    if context.photo_observations:
        document.add_heading("照片观察", level=1)
        _add_evidence_blocks(document, context.photo_observations)

    document.add_heading("综合判断", level=1)
    _add_evidence_blocks(document, context.integrated_judgement)

    document.add_heading("局限性", level=1)
    _add_bullets(document, context.limitations, empty_text="未记录额外局限性。")

    document.add_heading("建议与下一步", level=1)
    _add_evidence_blocks(document, context.recommendations)

    document.add_heading("附录：证据索引与审核信息", level=1)
    document.add_paragraph(
        "所有证据锚点、输入哈希、分析计划、运行环境与产物哈希以同一运行目录中的 run_manifest.json 为准。"
    )
    closing = document.add_paragraph()
    closing_run = closing.add_run(PENDING_STATUS)
    _set_font(closing_run)
    closing_run.bold = True
    closing_run.font.color.rgb = RGBColor.from_string("9B1C1C")

    path.parent.mkdir(parents=True, exist_ok=True)
    document.core_properties.title = context.title
    document.core_properties.subject = PENDING_STATUS
    document.core_properties.author = "Earphone Wear Test Skill"
    document.save(str(path))
    return path
