#!/usr/bin/env python3
"""Extract the five *original* laboratory SVG pictograms, not replacements."""
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT/"assets"/"lab-original.zip"
TARGET=ROOT/"assets"/"icons"
LABELS={"home":("главная","home"),"theory":("теория","theory"),"video":("видео","video"),"practice":("практика","practice"),"check":("проверка","check")}

def main():
    with zipfile.ZipFile(ARCHIVE) as z:
        svg=[i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".svg")]
        print("Found SVG files in original laboratory bundle:",len(svg),flush=True)
        for i in svg:print("  ",i.filename,flush=True)
        selected={}
        for key,tokens in LABELS.items():
            matches=[]
            for item in svg:
                path=item.filename.lower().replace("ё","е")
                leaf=Path(path).stem
                if any(t in leaf for t in tokens):
                    score=100*("пиктограмм" in path)+30*("svg" in path)+20*("icons" in path)-len(path)/1000
                    matches.append((score,item))
            if not matches:
                raise RuntimeError(f"No original SVG for {key} in supplied laboratory bundle")
            selected[key]=max(matches,key=lambda x:x[0])[1]
        if len(set(i.filename for i in selected.values()))!=5:
            raise RuntimeError("Not five distinct original pictogram files")
        TARGET.mkdir(parents=True,exist_ok=True)
        for key,item in selected.items():
            raw=z.read(item)
            root=ET.fromstring(raw)
            if root.tag!="{http://www.w3.org/2000/svg}svg" and not root.tag.endswith("}svg"):
                raise RuntimeError("Not a real SVG: "+item.filename)
            if re.search(rb"<script\b|<foreignObject\b|(?:href|xlink:href)\s*=\s*['\"]\s*(?:https?://|data:|javascript:)",raw,re.I):
                raise RuntimeError("Potentially unsafe original SVG: "+item.filename)
            output=TARGET/(key+".svg")
            output.write_bytes(raw)
            print("Extracted exact original:",item.filename,"=>",output.relative_to(ROOT),len(raw),"bytes",flush=True)

if __name__=="__main__":
    main()
