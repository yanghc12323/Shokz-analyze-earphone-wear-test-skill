"""Portable launcher for the artifact-tool workbook builder."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "skill" / "assets" / "earphone-wear-test-input.xlsx"
DEFAULT_REPORT_TEMPLATE = ROOT / "skill" / "assets" / "earphone-wear-report-template.docx"


def _frozen_sheet_view(match: re.Match[str]) -> str:
    prefix = match.group("prefix")
    attributes = match.group("attributes")
    return (
        f"<{prefix}:sheetView{attributes}>"
        f'<{prefix}:pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
        'state="frozen" />'
        f'<{prefix}:selection pane="bottomLeft" activeCell="A2" sqref="A2" />'
        f"</{prefix}:sheetView>"
    )


def patch_frozen_header_rows(path: Path) -> None:
    """Work around artifact-tool 2.8.6 dropping freeze panes during XLSX export."""

    temporary = path.with_name(f"{path.stem}.freeze-patch.xlsx")
    pattern = re.compile(
        r"<(?P<prefix>[A-Za-z][A-Za-z0-9]*):sheetView"
        r"(?P<attributes>[^>]*)\s*/>"
    )
    patched_sheets = 0
    try:
        with ZipFile(path, "r") as source, ZipFile(temporary, "w") as destination:
            for info in source.infolist():
                data = source.read(info.filename)
                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", info.filename):
                    xml = data.decode("utf-8")
                    xml, count = pattern.subn(
                        _frozen_sheet_view,
                        xml,
                        count=1,
                    )
                    if count != 1:
                        raise RuntimeError(f"could not freeze header row in {info.filename}")
                    data = xml.encode("utf-8")
                    patched_sheets += 1
                destination.writestr(info, data)
        if patched_sheets != 6:
            raise RuntimeError(f"expected 6 worksheets, patched {patched_sheets}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def find_node() -> Path:
    bundled = Path(sys.base_prefix).parent / "node" / "bin" / "node.exe"
    if bundled.is_file():
        return bundled
    discovered = shutil.which("node")
    if discovered:
        return Path(discovered)
    raise RuntimeError("Node.js was not found; pass --node with a Node.js executable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report-template-output", type=Path, default=DEFAULT_REPORT_TEMPLATE)
    args = parser.parse_args()
    node = args.node or find_node()
    command = [str(node), str(Path(__file__).with_suffix(".mjs")), str(args.output.resolve())]
    subprocess.run(
        command,
        cwd=ROOT,
        check=True,
    )
    patch_frozen_header_rows(args.output.resolve())
    args.output.with_suffix(args.output.suffix + ".inspect.ndjson").unlink(missing_ok=True)
    sys.path.insert(0, str(ROOT / "skill" / "scripts"))
    from earphone_wear.report import build_report_template

    build_report_template(args.report_template_output.resolve())


if __name__ == "__main__":
    main()
