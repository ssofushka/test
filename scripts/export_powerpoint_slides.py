#!/usr/bin/env python3
"""Export ORIGINAL PPTX slide frames using Microsoft PowerPoint itself.

No slides are reconstructed and no LibreOffice substitutions are used.
macOS: PowerPoint exports PDFs; the PDF is rasterized with PyMuPDF when
installed, otherwise with macOS PDFKit/Swift. Windows: native PowerPoint
COM exports PNG slides (PowerShell). Does not modify any .pptx file.
Outputs: slides/powerpoint/01/001.png ... and manifest.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PPTX = ROOT / "pptx"
OUTPUT = ROOT / "slides" / "powerpoint"
COUNTS = {1:32, 2:19, 3:19, 4:17, 5:9, 6:18, 7:17, 8:18, 9:18,
          10:19, 11:21, 12:20, 13:16}

def source_sha(path):
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            digest.update(chunk)
    return digest.hexdigest()

def validate_pptx(path,expected):
    with zipfile.ZipFile(path) as z:
        count=sum(bool(re.fullmatch(r"ppt/slides/slide[0-9]+\.xml",name)) for name in z.namelist())
    if count!=expected:
        raise RuntimeError(f"{path.name}: expected {expected} slides, found {count}")

def png_dimensions(path):
    with open(path,"rb") as f:
        head=f.read(24)
    if len(head)<24 or head[:8]!=b"\x89PNG\r\n\x1a\n" or head[12:16]!=b"IHDR":
        raise RuntimeError(f"Bad PNG: {path}")
    return struct.unpack(">II",head[16:24])

def validate_pngs(folder,count):
    images=sorted(folder.glob("*.png"))
    if len(images)!=count:
        raise RuntimeError(f"{folder.name}: expected {count} PNG slides; found {len(images)}")
    for n,file in enumerate(images,1):
        if file.name!=f"{n:03}.png":
            raise RuntimeError(f"Wrong order/name: {file}")
        width,height=png_dimensions(file)
        if width<1000 or height<500 or file.stat().st_size<1000:
            raise RuntimeError(f"Slide image too small: {file}")
    return images

APPLE_SCRIPT=r'''
on run argv
    set inputPath to item 1 of argv
    set outputPath to item 2 of argv
    tell application "Microsoft PowerPoint"
        activate
        open (POSIX file inputPath as alias)
        set p to active presentation
        save p in ((POSIX file outputPath) as text) as save as PDF
        close p
    end tell
end run
'''

def powerpoint_mac_pdf(pptx,pdf):
    command=["osascript","-e",APPLE_SCRIPT,str(pptx.resolve()),str(pdf.resolve())]
    result=subprocess.run(command,capture_output=True,text=True,timeout=240)
    if result.returncode or not pdf.exists() or pdf.stat().st_size<1000:
        raise RuntimeError(
            "Microsoft PowerPoint не смог экспортировать презентацию в PDF. "
            "Проверь, что он установлен, и разреши PyCharm/Terminal управлять приложением "
            "в настройках macOS. " + (result.stderr or result.stdout)[-500:]
        )

def render_pdf(pdf,folder):
    try:
        import fitz
    except ImportError:
        fitz=None
    if fitz is not None:
        with fitz.open(str(pdf)) as doc:
            for index,page in enumerate(doc):
                scale=1920/page.rect.width
                image=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
                image.save(str(folder/f"{index+1:03}.png"))
        return
    if sys.platform=="darwin":
        swift=shutil.which("swift")
        if swift:
            command=[swift,str(ROOT/"scripts/pdf_to_png.swift"),str(pdf),str(folder)]
            result=subprocess.run(command,capture_output=True,text=True,timeout=300)
            if result.returncode:
                raise RuntimeError("macOS PDFKit: "+result.stderr[-600:])
            return
    raise RuntimeError("Для экспорта PDF в PNG требуется PyMuPDF (pip install pymupdf) "
                       "или установленный Swift на macOS.")

def convert_mac(source,staging,lesson):
    pdf=staging/"PowerPoint.pdf"
    # If PowerPoint export was done manually, accept it instead of invoking AppleScript.
    manual=ROOT.parent/".office-class-pptx-exports"/f"{lesson:02}.pdf"
    if manual.is_file() and manual.stat().st_mtime>=source.stat().st_mtime:
        shutil.copy2(manual,pdf)
    else:
        powerpoint_mac_pdf(source,pdf)
    render_pdf(pdf,staging/"images")

def convert_windows(source,staging,lesson):
    target=staging/"slides-export"
    script=ROOT/"scripts/export_powerpoint_windows.ps1"
    result=subprocess.run([
        "powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",
        str(script),str(source.resolve()),str(target.resolve())
    ],capture_output=True,text=True,timeout=240)
    if result.returncode:
        raise RuntimeError("PowerPoint export failed: "+result.stderr[-650:])
    exported=sorted(
        (p for p in target.rglob("*") if p.suffix.lower()==".png"),
        key=lambda p:int(re.search(r"(\d+)(?=\.png$)",p.name,re.I).group(1))
        if re.search(r"(\d+)(?=\.png$)",p.name,re.I) else 9999
    )
    if not exported:raise RuntimeError("Microsoft PowerPoint produced no PNG images")
    for n,image in enumerate(exported,1):
        shutil.copy2(image,staging/"images"/f"{n:03}.png")

def render_all():
    operating=platform.system()
    if operating not in ("Darwin","Windows"):
        raise RuntimeError("Точный экспорт из PowerPoint доступен на macOS или Windows.")
    if operating=="Darwin" and not (
        Path("/Applications/Microsoft PowerPoint.app").exists() or
        Path.home().joinpath("Applications/Microsoft PowerPoint.app").exists()
    ):
        raise RuntimeError("Не найден установленный Microsoft PowerPoint для Mac.")
    OUTPUT.mkdir(parents=True,exist_ok=True)
    records={}
    manifest=OUTPUT/"manifest.json"
    if manifest.exists():
        try:records=json.loads(manifest.read_text("utf-8")).get("lessons",{})
        except (ValueError,TypeError):records={}
    for lesson,count in COUNTS.items():
        key=f"{lesson:02}"
        source=PPTX/f"{key}.pptx"
        if not source.is_file():raise RuntimeError(f"Original PPTX missing: {source}")
        validate_pptx(source,count)
        checksum=source_sha(source)
        target=OUTPUT/key
        if records.get(key,{}).get("source_sha256")==checksum and target.is_dir():
            try:
                validate_pngs(target,count)
                print(f"Тема {key}: готова, оригинальная версия уже есть",flush=True)
                continue
            except RuntimeError:pass
        print(f"Тема {key}: экспортируем слайды из Microsoft PowerPoint...",flush=True)
        with tempfile.TemporaryDirectory(prefix=f"office-class-original-{key}-") as folder:
            staging=Path(folder)
            (staging/"images").mkdir()
            if operating=="Darwin":convert_mac(source,staging,lesson)
            else:convert_windows(source,staging,lesson)
            images=validate_pngs(staging/"images",count)
            if source_sha(source)!=checksum:
                raise RuntimeError("Original PPTX changed unexpectedly.")
            target.mkdir(parents=True,exist_ok=True)
            for stale in target.glob("*.png"):stale.unlink()
            for item in images:shutil.copy2(item,target/item.name)
            records[key]={"count":count,"source_sha256":checksum,
                          "renderer":"Microsoft PowerPoint"}
        manifest.write_text(json.dumps({
            "renderer":"Microsoft PowerPoint",
            "source":"unmodified original slide objects",
            "lessons":records},indent=2,ensure_ascii=False)+"\n","utf-8")
        print(f"Тема {key}: {count} слайдов готовы",flush=True)
    print("Точный просмотр готов: "+str(sum(COUNTS.values()))+" слайдов.",flush=True)
    return True

if __name__=="__main__":
    try:render_all()
    except Exception as error:
        print("Экспорт не завершён: "+str(error),file=sys.stderr)
        raise SystemExit(1)
