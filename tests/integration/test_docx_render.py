import posixpath
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from earphone_wear.report import EvidenceBlock, ReportContext, build_pending_report
from lxml import etree

NAMESPACES = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def test_docx_has_valid_relationships_and_fixed_table_geometry(runtime_path: Path) -> None:
    context = ReportContext(
        study_id="wear-integration",
        title="耳机佩戴测试报告",
        objective="验证报告结构。",
        executive_summary=[
            EvidenceBlock(
                block_type="fact", text="完成结构检查。", evidence_anchor="test:fact"
            )
        ],
        subject_flow=[{"阶段": "纳入", "人数": 10}, {"阶段": "完成", "人数": 9}],
    )
    path = build_pending_report(context, runtime_path / "report.docx")

    with ZipFile(path) as archive:
        names = set(archive.namelist())
        for rel_name in [name for name in names if name.endswith(".rels")]:
            root = etree.fromstring(archive.read(rel_name))
            for relationship in root.findall("r:Relationship", NAMESPACES):
                target = relationship.get("Target", "")
                if relationship.get("TargetMode") == "External" or not target:
                    continue
                base = Path(rel_name).parent.parent if Path(rel_name).parent.name == "_rels" else Path()
                resolved = posixpath.normpath((base / target).as_posix())
                assert resolved in names or target.startswith("/")

        document_xml = etree.fromstring(archive.read("word/document.xml"))
        tables = document_xml.findall(".//w:tbl", NAMESPACES)
        assert tables
        for table in tables:
            layout = table.find("w:tblPr/w:tblLayout", NAMESPACES)
            assert layout is not None
            assert layout.get(f"{{{NAMESPACES['w']}}}type") == "fixed"

    doc = Document(path)
    assert all(paragraph.text.strip() for paragraph in doc.paragraphs if paragraph.style.name.startswith("Heading"))


def test_renderer_cli_is_packaged(project_root: Path) -> None:
    renderer = project_root / "tools" / "render_docx.py"
    assert renderer.is_file()
