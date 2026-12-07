#!/usr/bin/env python3
"""Prepare publication copies of user-provided PPTX, DOCX and PDF assets.

Does not edit the originals. Keeps 10А / 10Б inside exercises: only the
literal audience label «10 класс» / «10 КЛАСС» is removed.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
IN = ROOT / "incoming"
OUT = ROOT / "prepared"
PATTERN = re.compile(r"(?:\s*[·•|]\s*)?(?:10\s*класс|1\s*0\s*к\s*л\s*а\s*с\s*с)(?:\s*[·•|]\s*)?", re.IGNORECASE)
TEXT_NS = {
    "pptx": "{http://schemas.openxmlformats.org/drawingml/2006/main}t",
    "docx": "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t",
}


def clean_text(text: str) -> str:
    after = PATTERN.sub(" · ", text)
    after = re.sub(r"\s*·\s*·\s*", " · ", after)
    return after.strip(" ·") if after != text else text


def rewrite_office(path: Path, target: Path, kind: str) -> int:
    changed = 0
    with zipfile.ZipFile(path, "r") as source, zipfile.ZipFile(target, "w") as out:
        for info in source.infolist():
            data = source.read(info.filename)
            name = info.filename
            is_xml = name.endswith(".xml") and (
                kind == "pptx" and name.startswith(("ppt/slides/", "ppt/notesSlides/")) or
                kind == "docx" and name.startswith("word/")
            )
            if is_xml and b"10" in data:
                try:
                    xml = ET.fromstring(data)
                    suffix = TEXT_NS[kind]
                    for paragraph in xml.iter():
                        if not paragraph.tag.endswith(("}p", "}tc", "}txBody")):
                            continue
                        segments = [x for x in paragraph.iter() if x.tag == suffix]
                        if not segments:
                            continue
                        original = "".join(x.text or "" for x in segments)
                        cleaned = clean_text(original)
                        if cleaned == original:
                            continue
                        # Minimize changes: if one text run contains the label,
                        # edit that run alone to preserve its font and alignment.
                        edited = False
                        for span in segments:
                            one = clean_text(span.text or "")
                            if one != (span.text or ""):
                                span.text = one
                                edited = True
                                changed += 1
                        if not edited:
                            # Label split between runs: redistribute into first run.
                            segments[0].text = cleaned
                            for span in segments[1:]:
                                span.text = ""
                            changed += 1
                    if changed:
                        data = ET.tostring(xml, encoding="utf-8", xml_declaration=True)
                except ET.ParseError:
                    pass
            out.writestr(info, data)
    return changed


def redact_pdf(path: Path, output: Path):
    try:
        import fitz
    except ImportError:
        print(f"SKIP {path.name}: install PyMuPDF for removal from PDF")
        return False
    document = fitz.open(path)
    count = 0
    for page in document:
        for term in ("10 КЛАСС", "10 класс", "10 Класс", "1 0 К Л А С С"):
            for rect in page.search_for(term):
                page.add_redact_annot(rect, fill=(1, 1, 1))
                count += 1
        if count:
            page.apply_redactions()
    document.save(str(output), garbage=4, deflate=True)
    document.close()
    print(f"PDF {path.name}: removed {count} audience labels")
    return True


def safe_extract_zip(path: Path, dest: Path):
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            relative = Path(member.filename)
            if relative.is_absolute() or ".." in relative.parts:
                continue
            if relative.suffix.lower() not in {".pdf", ".docx", ".pptx", ".ods", ".xlsx", ".mp4"}:
                continue
            target = dest / relative.name
            with archive.open(member) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def main():
    if not IN.exists():
        IN.mkdir(parents=True)
        print(f"Place your presentation, PDF, ODS and ZIP files in {IN} and rerun.")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        expanded = Path(folder)
        for zip_path in IN.rglob("*.zip"):
            safe_extract_zip(zip_path, expanded)
        candidates = list(IN.rglob("*")) + list(expanded.iterdir())
        for path in candidates:
            if not path.is_file():
                continue
            ext = path.suffix.lower()
            target = OUT / path.name
            try:
                if ext in (".pptx", ".docx"):
                    edits = rewrite_office(path, target, ext[1:])
                    print(f"{path.name}: updated audience labels ({edits})")
                elif ext == ".pdf":
                    redact_pdf(path, target)
                elif ext in {".ods", ".xlsx", ".mp4"}:
                    shutil.copy2(path, target)
            except Exception as exc:
                print(f"ERROR {path.name}: {exc}")
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if office:
        for source in OUT.glob("*.pptx"):
            try:
                subprocess.run([office, "--headless", "--convert-to", "pdf",
                                "--outdir", str(OUT), str(source)],
                               check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                pdf = OUT / (source.stem + ".pdf")
                if pdf.exists():
                    # Converted slides already have sanitized text from PPTX.
                    print("Converted:", pdf.name)
            except subprocess.CalledProcessError:
                print("Could not convert:", source.name)
    else:
        print("LibreOffice not found: convert prepared PPTX files to PDF manually.")
    print("Publication copies:", OUT)


if __name__ == "__main__":
    main()
