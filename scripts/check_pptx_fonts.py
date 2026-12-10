#!/usr/bin/env python3
"""Report PowerPoint font families and font availability on rendering runner."""
from pathlib import Path
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET
import re, subprocess, zipfile

ROOT=Path(__file__).resolve().parents[1]
FONT_TAGS={"latin","ea","cs"}
ns="{http://schemas.openxmlformats.org/drawingml/2006/main}"
for fname in sorted((ROOT/"pptx").glob("*.pptx")):
    found=Counter()
    examples=defaultdict(list)
    with zipfile.ZipFile(fname) as z:
        slides=[x for x in z.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml",x)]
        for slide in slides:
            tree=ET.fromstring(z.read(slide))
            for node in tree.iter():
                if node.tag.rsplit("}",1)[-1] in FONT_TAGS:
                    face=node.get("typeface")
                    if face and not face.startswith("+"):
                        found[face]+=1
                        if len(examples[face])<3:examples[face].append(slide)
        for theme in (x for x in z.namelist() if re.fullmatch(r"ppt/theme/theme[0-9]+\.xml",x)):
            tree=ET.fromstring(z.read(theme))
            for node in tree.iter():
                if node.tag.rsplit("}",1)[-1] in FONT_TAGS:
                    face=node.get("typeface")
                    if face and not face.startswith("+"):
                        found["[theme]"+face]+=1
    print(fname.name,len(slides),"slides",dict(found),flush=True)

print("FONT_AVAILABILITY")
seen=["Arial","Aptos","Aptos Display","Calibri","Cambria","Montserrat","Georgia","Times New Roman","Verdana","Roboto","Inter","Segoe UI","Century Gothic","DejaVu Sans","Liberation Sans"]
for name in seen:
    result=subprocess.run(["fc-match","-f","%{family}: %{file}\\n",name],capture_output=True,text=True)
    print(f"{name} -> {result.stdout.strip()}",flush=True)
