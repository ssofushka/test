#!/usr/bin/env python3
"""Install sanitized local course assets into the self-hosted site.

The uploaded PPTX/PDF/ODS files are not tracked by Git; this helper
publishes the files and registers them with the existing server API.
Run scripts/prepare_materials.py first to sanitize public copies.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "public" / "data" / "course.json"
PREPARED = ROOT / "prepared"
INCOMING = ROOT / "incoming"
MEDIA = ROOT / "public" / "media"
INDEX = ROOT / "private" / "media.json"
KINDS = {"presentation": ("slides", ".pdf"),
         "assignment": ("assignment", ".pdf"),
         "template": ("template", ".ods"),
         "example": ("example", ".ods"),
         "topics": ("topics", ".pdf")}
PAGES = {1: 32, 2: 19, 3: 19, 4: 17, 5: 9, 6: 18, 7: 17, 8: 18, 9: 18, 10: 19, 11: 21, 12: 20, 13: 16}


def find_file(root: Path, name: str) -> Path | None:
    if not name or not root.exists():
        return None
    direct = root / name
    if direct.is_file():
        return direct
    # PowerPoint downloads often arrive with (1), (2), etc. suffixes.
    expected = Path(name)
    normalize = lambda stem: re.sub(r"\\(\\d+\\)$", "", stem).strip().casefold()
    candidates = sorted(
        p for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() == expected.suffix.lower()
        and normalize(p.stem) == normalize(expected.stem)
    )
    return candidates[0] if candidates else None

def source_for(kind: str, original: str) -> Path | None:
    if not original:
        return None
    if kind == "presentation":
        # Browsers display PDF, so expect a converted sanitized slide deck.
        name = str(Path(original).with_suffix(".pdf"))
    else:
        name = original
    return find_file(PREPARED, name)


def install() -> int:
    if not COURSE.exists():
        print("Course manifest is missing", file=sys.stderr)
        return 2
    course = json.loads(COURSE.read_text("utf-8"))
    index = json.loads(INDEX.read_text("utf-8")) if INDEX.exists() else {}
    MEDIA.mkdir(parents=True, exist_ok=True)
    total, missing = 0, []
    for lesson in course["lessons"]:
        num = int(lesson["id"])
        for src_key, (kind, suffix) in KINDS.items():
            filename = lesson.get("source", {}).get(src_key, "")
            if not filename:
                continue
            source = source_for(src_key, filename)
            if source is None:
                missing.append(f"{num:02d}: {filename}")
                continue
            dest_dir = MEDIA / f"{num:02d}"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / (kind + suffix)
            shutil.copyfile(source, dest)
            record = {"url": f"/media/{num:02d}/{dest.name}",
                      "filename": filename if kind != "slides" else source.name}
            if kind == "slides":
                original_pptx = find_file(PREPARED, filename)
                if original_pptx and original_pptx.suffix.lower() == ".pptx":
                    shutil.copyfile(original_pptx, dest_dir / "presentation.pptx")
                    record["original_url"] = f"/media/{num:02d}/presentation.pptx"
                if num in PAGES:
                    record["pages"] = PAGES[num]
            index.setdefault(str(num), {})[kind] = record
            total += 1
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Installed materials: {total}")
    if missing:
        print(f"Not yet available: {len(missing)}")
        for item in missing:
            print("  -", item)
    print("Open the site; the lesson pages now link to these files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(install())
