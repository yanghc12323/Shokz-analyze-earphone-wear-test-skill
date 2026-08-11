from pathlib import Path

from docx import Document
from earphone_wear.report import EvidenceBlock, ReportContext, ReportFigure, build_pending_report


def report_context() -> ReportContext:
    return ReportContext(
        study_id="wear-001",
        title="耳机佩戴测试报告",
        objective="比较候选样机与参考样机在 120 分钟佩戴下的舒适性。",
        executive_summary=[
            EvidenceBlock(
                block_type="fact",
                text="候选样机舒适度均值为 7.2 分。",
                evidence_anchor="analysis:comfort_welch",
            )
        ],
        quantitative_results=[
            EvidenceBlock(
                block_type="inference",
                text="组间差异的 95% 置信区间跨越零。",
                evidence_anchor="analysis:comfort_welch",
            )
        ],
        qualitative_results=[
            EvidenceBlock(
                block_type="engineering_interpretation",
                text="耳后局部压力是值得进一步验证的结构线索。",
                evidence_anchor="theme:postauricular_pressure",
            )
        ],
        integrated_judgement=[
            EvidenceBlock(
                block_type="fact",
                text="当前证据不足以作出通过/不通过结论。",
                evidence_anchor="gate:decision_mode",
            )
        ],
        recommendations=[
            EvidenceBlock(
                block_type="recommendation",
                text="开展针对耳后接触区的结构复测。",
                evidence_anchor="recommendation:R1",
            )
        ],
        limitations=["样本量较小，推断结果需谨慎解释。"],
        quality_issues=["主要量化指标无阻断项。"],
        subject_flow=[{"阶段": "纳入", "人数": 12}, {"阶段": "完成", "人数": 12}],
    )


def test_pending_report_contains_status_and_sections(runtime_path: Path) -> None:
    path = build_pending_report(report_context(), runtime_path / "report.docx")
    doc = Document(path)
    text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
    text += "\n" + "\n".join(
        paragraph.text
        for section in doc.sections
        for paragraph in [*section.header.paragraphs, *section.footer.paragraphs]
    )

    assert "待人因工程师审核" in text
    for heading in ["执行摘要", "数据质量", "量化结果", "定性结果", "综合判断"]:
        assert heading in text


def test_report_uses_distinct_evidence_block_styles(runtime_path: Path) -> None:
    path = build_pending_report(report_context(), runtime_path / "report.docx")
    doc = Document(path)
    styles = {paragraph.style.name for paragraph in doc.paragraphs}

    assert {
        "Evidence Fact",
        "Evidence Inference",
        "Engineering Interpretation",
        "Evidence Recommendation",
    }.issubset(styles)


def test_only_manifest_listed_images_are_inserted(runtime_path: Path) -> None:
    image = runtime_path / "unauthorized.png"
    image.write_bytes(b"not a real image")
    context = report_context().model_copy(
        update={
            "figures": [
                ReportFigure(
                    source=image,
                    manifest_path="photos/P001.png",
                    caption="未经授权照片",
                    kind="photo",
                )
            ],
            "manifest_artifact_paths": set(),
        }
    )

    path = build_pending_report(context, runtime_path / "report.docx")

    assert len(Document(path).inline_shapes) == 0
