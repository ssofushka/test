#!/usr/bin/env python3
"""Remove only the audience-grade label from uploaded practical PDFs.

Preserves all original diagrams, fonts, formulas, other text and table values.
10А / 10Б inside learning examples and blank "Класс" fields are untouched.
"""
from pathlib import Path
import re
import fitz

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
FILES = sorted(TASKS.glob("*.pdf"))
if len(FILES) != 14:
    raise SystemExit(f"Expected 14 assignment files; found {len(FILES)}")

changed_count = 0
for path in FILES:
    doc = fitz.open(str(path))
    hits = 0
    for page in doc:
        for term in ("10 КЛАСС", "10 класс"):
            for rect in page.search_for(term):
                # Remove only the top-of-page audience marker, not actual
                # school classes and grade-level examples within the assignment.
                if rect.y0 > page.rect.height * 0.18:
                    continue
                page.add_redact_annot(fitz.Rect(
                    max(0, rect.x0 - 1.8), max(0, rect.y0 - 1),
                    min(page.rect.width, rect.x1 + 1.8),
                    min(page.rect.height, rect.y1 + 1)
                ), fill=(1, 1, 1))
                hits += 1
        if hits:
            page.apply_redactions()
    if not hits:
        raise RuntimeError(f"No audience marking found in {path.name}. Check source before publication.")
    dest = path.with_suffix(".cleaned.pdf")
    doc.save(str(dest), garbage=4, deflate=True)
    doc.close()
    with fitz.open(str(dest)) as check:
        for page in check:
            if "10 КЛАСС" in page.get_text().upper()[:700]:
                raise RuntimeError(f"Audience marking still visible in {path.name}")
        if not len(check):
            raise RuntimeError(f"No pages in cleaned {path.name}")
    dest.replace(path)
    changed_count += 1
    print(f"Prepared {path.name}: removed {hits} header marking(s)", flush=True)

print(f"Verified {changed_count} PDFs while keeping original assignment contents.")
