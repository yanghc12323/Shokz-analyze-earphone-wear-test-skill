"""Render DOCX pages to PNG using LibreOffice or Microsoft Word."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4


def _libreoffice_to_pdf(source: Path, pdf_path: Path) -> bool:
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if not executable:
        return False
    profile = pdf_path.parent / f".lo-profile-{uuid4().hex}"
    profile.mkdir(parents=True)
    try:
        subprocess.run(
            [
                executable,
                "--headless",
                f"-env:UserInstallation={profile.resolve().as_uri()}",
                "--convert-to",
                "pdf",
                "--outdir",
                str(pdf_path.parent),
                str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        generated = pdf_path.parent / f"{source.stem}.pdf"
        if generated.is_file() and generated != pdf_path:
            generated.replace(pdf_path)
        return pdf_path.is_file()
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def _word_to_pdf(source: Path, pdf_path: Path) -> bool:
    if os.name != "nt":
        return False
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return False
    script = r"""
$sourceDoc = $env:EARPHONE_WEAR_DOCX_SOURCE
$renderPdf = $env:EARPHONE_WEAR_PDF_OUTPUT
$wordApp = $null
$wordDoc = $null
try {
  $wordApp = New-Object -ComObject Word.Application
  $wordApp.Visible = $false
  $wordApp.DisplayAlerts = 0
  $wordDoc = $wordApp.Documents.Open($sourceDoc, $false, $true)
  $wordDoc.ExportAsFixedFormat($renderPdf, 17)
} finally {
  if ($null -ne $wordDoc) { $wordDoc.Close(0) }
  if ($null -ne $wordApp) { $wordApp.Quit() }
}
"""
    environment = os.environ.copy()
    environment["EARPHONE_WEAR_DOCX_SOURCE"] = str(source)
    environment["EARPHONE_WEAR_PDF_OUTPUT"] = str(pdf_path)
    subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
        check=True,
        env=environment,
    )
    return pdf_path.is_file()


def _pdf_to_pngs(pdf_path: Path, output_dir: Path, *, dpi: int) -> list[Path]:
    executable = shutil.which("pdftoppm")
    if not executable:
        raise RuntimeError("pdftoppm is required to rasterize the rendered PDF")
    executable_path = Path(executable)
    if executable_path.suffix.lower() in {".cmd", ".bat"}:
        bundled_executable = (
            executable_path.parents[2] / "native" / "poppler" / "Library" / "bin" / "pdftoppm.exe"
        )
        if bundled_executable.is_file():
            executable = str(bundled_executable)
    prefix = output_dir / "page"
    command = [executable, "-png", "-r", str(dpi), str(pdf_path), str(prefix)]
    if executable.lower().endswith((".cmd", ".bat")):
        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", *command]
    subprocess.run(command, check=True)
    pages = sorted(output_dir.glob("page-*.png"))
    if not pages:
        raise RuntimeError("renderer produced no page PNGs")
    return pages


def render_docx(source: Path, output_dir: Path, *, emit_pdf: bool = False, dpi: int = 144) -> list[Path]:
    """Render all DOCX pages and return their PNG paths."""

    source = source.resolve()
    output_dir = output_dir.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / f"{source.stem}.pdf"
    for old_page in output_dir.glob("page-*.png"):
        old_page.unlink()

    if not _libreoffice_to_pdf(source, pdf_path) and not _word_to_pdf(source, pdf_path):
        raise RuntimeError("neither LibreOffice nor Microsoft Word rendering is available")
    pages = _pdf_to_pngs(pdf_path, output_dir, dpi=dpi)
    if not emit_pdf:
        pdf_path.unlink(missing_ok=True)
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", "--output_dir", type=Path, required=True)
    parser.add_argument("--emit-pdf", "--emit_pdf", action="store_true")
    parser.add_argument("--dpi", type=int, default=144)
    args = parser.parse_args()
    pages = render_docx(args.source, args.output_dir, emit_pdf=args.emit_pdf, dpi=args.dpi)
    for page in pages:
        print(page)


if __name__ == "__main__":
    main()
