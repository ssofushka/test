#!/usr/bin/env python3
"""Build a self-contained Office Class application with original slides and videos.

The browser needs no local HTTP server: open offline/index.html directly.
Original source decks stay in offline/source; distributed PPTX are cleaned
copies with the same slide objects/layouts and no audience-grade header.
"""
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"offline"
SOURCE=APP/"source"
CLEAN=APP/"pptx"
PDF=APP/"slides"
VIDEOS=APP/"videos"
DATA=APP/"data.js"
PAGES={1:32,2:19,3:19,4:17,5:9,6:18,7:17,8:18,9:18,10:19,11:21,12:20,13:16}
sys.path.insert(0,str(ROOT/"scripts"))
from prepare_materials import rewrite_office


def slide_count(path):
    with zipfile.ZipFile(path) as z:
        return len([n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml",n)])


def contains_audience_label(path):
    """Check all XML text in each slide (not just one PowerPoint run)."""
    ns="{http://schemas.openxmlformats.org/drawingml/2006/main}t"
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not re.fullmatch(r"ppt/slides/slide[0-9]+\.xml",name):
                continue
            root=ET.fromstring(z.read(name))
            txt="".join(n.text or "" for n in root.iter() if n.tag==ns)
            if re.search(r"10\s*класс|1\s*0\s*к\s*л\s*а\s*с\s*с",txt,re.I):
                return name
    return None


def build():
    if not DATA.exists(): raise RuntimeError("offline/data.js not found")
    office=shutil.which("libreoffice") or shutil.which("soffice")
    if not office: raise RuntimeError("Install LibreOffice Impress to render the original slides.")
    CLEAN.mkdir(exist_ok=True,parents=True)
    PDF.mkdir(exist_ok=True,parents=True)
    VIDEOS.mkdir(exist_ok=True,parents=True)
    expected=0
    for i in range(1,14):
        n=f"{i:02d}"
        src=SOURCE/(n+".pptx")
        clean=CLEAN/(n+".pptx")
        target=PDF/(n+".pdf")
        video_source=ROOT/"public"/"media"/n/"video.mp4"
        if not src.is_file(): raise RuntimeError("Original missing: "+str(src))
        if slide_count(src)!=PAGES[i]:
            raise RuntimeError(f"Original slide count mismatch in {n}: {slide_count(src)} vs {PAGES[i]}")
        changes=rewrite_office(src,clean,"pptx")
        bad=contains_audience_label(clean)
        if bad:
            raise RuntimeError(f"Audience label still present in {n} on {bad}")
        # LibreOffice converts each actual PPTX page; no retyping or replacing diagrams.
        args=[office,"-env:UserInstallation="+(APP/("lo-profile-"+n)).resolve().as_uri(),
              "--headless","--convert-to","pdf","--outdir",str(PDF),str(clean)]
        run=subprocess.run(args,capture_output=True,text=True,timeout=180)
        created=PDF/(n+".pdf")
        if run.returncode or not created.is_file() or created.stat().st_size<1000:
            raise RuntimeError(f"PDF failed for {n}:\n{run.stdout}\n{run.stderr}")
        if shutil.which("pdfinfo"):
            info=subprocess.run(["pdfinfo",str(created)],capture_output=True,text=True).stdout
            match=re.search(r"^Pages:\s*(\d+)",info,re.M)
            if match and int(match.group(1))!=PAGES[i]:
                raise RuntimeError(f"Converted PDF pages do not match presentation {n}")
        if not video_source.is_file():
            raise RuntimeError(f"Video for lesson {n} missing: {video_source}")
        shutil.copyfile(video_source,VIDEOS/(n+".mp4"))
        print(f"Lesson {n}: {PAGES[i]} original slides, {changes} audience-label replacements; PDF/PPTX/video ready",flush=True)
        expected+=1
    print(f"Complete: {expected} original-layout slide decks, 13 MP4 videos and offline app.",flush=True)


if __name__=="__main__":
    build()
