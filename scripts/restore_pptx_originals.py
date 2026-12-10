#!/usr/bin/env python3
"""Patch only the literal audience label in user-supplied original PPTX files.

Unlike LibreOffice conversion, this operation never opens, reflows,
renders, or rewrites slides. It copies ZIP members verbatim except for
the text bytes of a:t nodes containing "10 класс", including split runs.
All shapes, positions, animations, font settings and media are preserved.
"""
from __future__ import annotations
import argparse
import html
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = {1:32, 2:19, 3:19, 4:17, 5:9, 6:18, 7:17, 8:18, 9:18,
         10:19, 11:21, 12:20, 13:16}
SLIDE_FILE = re.compile(r"ppt/slides/slide[0-9]+\.xml$")
PARA = re.compile(rb"<a:p(?:\s[^>]*)?>.*?</a:p>", re.DOTALL)
TEXT = re.compile(rb"(<a:t(?:\s[^>]*)?>)(.*?)(</a:t>)", re.DOTALL)
# Avoid changing exercise content such as 10А, 10Б or "10 классов".
# Also remove a trailing audience-label separator to avoid a double bullet
# such as "ИНФОРМАТИКА · · LIBREOFFICE CALC" on title slides.
LABEL = re.compile(r"(?<![\w])(?:10\s*класс|1\s*0\s*к\s*л\s*а\s*с\s*с)(?:\s*[·•|]\s*)?(?![\w])", re.I)


def patch_paragraph(raw):
    spans = list(TEXT.finditer(raw))
    if not spans:
        return raw, 0
    decoded = [html.unescape(span.group(2).decode("utf-8")) for span in spans]
    combined = "".join(decoded)
    matches = list(LABEL.finditer(combined))
    if not matches:
        return raw, 0
    cursor = 0
    changes = []
    for span, original in zip(spans, decoded):
        start = cursor
        end = cursor + len(original)
        cursor = end
        keep = [True] * len(original)
        for match in matches:
            begin = max(start, match.start())
            stop = min(end, match.end())
            for index in range(begin, stop):
                keep[index - start] = False
        edited = "".join(ch for ch, included in zip(original, keep) if included)
        if edited != original:
            replacement = html.escape(edited, quote=False).encode("utf-8")
            changes.append((span.start(2), span.end(2), replacement))
    for start, end, replacement in reversed(changes):
        raw = raw[:start] + replacement + raw[end:]
    return raw, len(matches)


def patch_xml(source):
    matches = 0
    def callback(match):
        nonlocal matches
        new, count = patch_paragraph(match.group())
        matches += count
        return new
    result = PARA.sub(callback, source)
    return result, matches


def edit_original(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    modified = []
    with zipfile.ZipFile(source) as incoming, zipfile.ZipFile(destination, "w") as outgoing:
        for entry in incoming.infolist():
            content = incoming.read(entry.filename)
            if SLIDE_FILE.fullmatch(entry.filename):
                changed, count = patch_xml(content)
                if count:
                    modified.append(entry.filename)
                    total += count
                    content = changed
            # Copy the original member info: slide layout, objects, fonts,
            # images, relationships, transitions and animations are not modified.
            outgoing.writestr(entry, content)
    return total, modified


def validate(source, output, expected_pages):
    with zipfile.ZipFile(source) as before, zipfile.ZipFile(output) as after:
        assert before.namelist() == after.namelist(), "PPTX package contents changed"
        slide_files = [name for name in before.namelist() if SLIDE_FILE.fullmatch(name)]
        assert len(slide_files) == expected_pages, "Unexpected slide count"
        for name in before.namelist():
            old, new = before.read(name), after.read(name)
            if not SLIDE_FILE.fullmatch(name):
                assert old == new, f"Non-slide changed: {name}"
            elif old != new:
                # The only legal change is removing a matching audience label
                # from within the existing a:t text, not altering XML structure.
                old_paragraphs = PARA.findall(old)
                new_paragraphs = PARA.findall(new)
                assert len(old_paragraphs) == len(new_paragraphs), name
                for a, b in zip(old_paragraphs, new_paragraphs):
                    reference, _ = patch_paragraph(a)
                    assert reference == b, f"Unexpected slide changes: {name}"
            assert before.getinfo(name).date_time == after.getinfo(name).date_time
        return len(slide_files)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", type=Path, default=ROOT / "originals/offline/source")
    parser.add_argument("--output", type=Path, default=ROOT / "pptx")
    args = parser.parse_args()
    for i, pages in PAGES.items():
        name = f"{i:02d}.pptx"
        source = args.sources / name
        target = args.output / name
        if not source.is_file():
            raise SystemExit(f"Original is missing: {source}")
        count, paths = edit_original(source, target)
        verified = validate(source, target, pages)
        print(f"{name}: {verified} original slides; removed {count} audience labels; "
              f"altered only {len(paths)} text-only XML slide members", flush=True)


if __name__ == "__main__":
    main()
