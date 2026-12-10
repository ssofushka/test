#!/usr/bin/env python3
"""Build full-slide WebP previews from the patched original PPTX packages.

PPTX remains the source of truth. No slide text, object, picture or coordinate
is regenerated. To avoid reflow, fail unless compatible fonts are installed:
Calibri->Carlito, Cambria->Caladea, Courier New->Liberation Mono.
PDF exists only temporarily as a rasterization intermediate and is never
shipped with the site. Browser displays the entire slide as ONE bitmap.
"""
from __future__ import annotations
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PPTX = ROOT / "pptx"
OUTPUT = ROOT / "slides"
COUNTS = {1:32, 2:19, 3:19, 4:17, 5:9, 6:18, 7:17, 8:18, 9:18,
          10:19, 11:21, 12:20, 13:16}

FONT_MAP = {
    "Calibri": ("Carlito",),
    "Cambria": ("Caladea",),
    "Courier New": ("Liberation Mono", "Courier New"),
}

def run(*args, **kwargs):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, **kwargs)

def fonts_ready():
    for source, accepted in FONT_MAP.items():
        name = run("fc-match", "-f", "%{family}\n", source).stdout.strip()
        if not any(target.lower() in name.lower() for target in accepted):
            raise RuntimeError(
                f"Typography mismatch: '{source}' resolves to '{name}', "
                f"not the metric-compatible {accepted}. "
                "Install Carlito, Caladea, Liberation Mono and fontconfig."
            )
        print(f"FONT {source} -> {name}", flush=True)

def slide_count(path):
    with zipfile.ZipFile(path) as archive:
        return sum(
            bool(re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", item))
            for item in archive.namelist()
        )

def main():
    for binary in ("libreoffice", "pdfinfo", "pdftoppm", "cwebp", "fc-match"):
        if not shutil.which(binary):
            raise RuntimeError(f"Missing command {binary}")
    fonts_ready()
    OUTPUT.mkdir(exist_ok=True, parents=True)
    total_bytes = 0
    slides_rendered = 0
    for lesson, expected in COUNTS.items():
        key = f"{lesson:02d}"
        src = PPTX / (key + ".pptx")
        if not src.is_file() or slide_count(src) != expected:
            raise RuntimeError(f"Original PPTX / slide count is wrong: {src}")
        with tempfile.TemporaryDirectory(prefix=f"office-class-slide-{key}-") as folder:
            temp = Path(folder)
            profile = (temp / "profile").as_uri()
            run("libreoffice", "-env:UserInstallation=" + profile,
                "--headless", "--convert-to", "pdf", "--outdir",
                str(temp), str(src), timeout=180)
            pdf = temp / (key + ".pdf")
            if not pdf.exists() or pdf.stat().st_size < 1000:
                raise RuntimeError(f"Rendering produced no PDF for {src}")
            information = run("pdfinfo", str(pdf)).stdout
            pages = re.search(r"^Pages:\s*(\d+)", information, re.M)
            if pages is None or int(pages.group(1)) != expected:
                raise RuntimeError(f"Page count mismatch for {src}")
            basename = temp / "raster"
            run("pdftoppm", "-png", "-scale-to-x", "1920",
                "-scale-to-y", "-1", str(pdf), str(basename), timeout=240)
            previews = sorted(temp.glob("raster-*.png"))
            if len(previews) != expected:
                raise RuntimeError(f"{key}: expected {expected} images; got {len(previews)}")
            destination = OUTPUT / key
            destination.mkdir(parents=True, exist_ok=True)
            existing = {p.name for p in destination.glob("*.webp")}
            generated = set()
            for n, image in enumerate(previews, 1):
                filename = f"{n:03d}.webp"
                output = destination / filename
                run("cwebp", "-quiet", "-q", "95", "-m", "5",
                    str(image), "-o", str(output), timeout=60)
                data = output.read_bytes()
                if len(data) < 500 or not data.startswith(b"RIFF") or data[8:12] != b"WEBP":
                    raise RuntimeError(f"Invalid WebP: {output}")
                total_bytes += len(data)
                generated.add(filename)
            for stale in existing - generated:
                (destination / stale).unlink()
            slides_rendered += expected
            print(f"RENDERED {key}: {expected} slides / full-resolution WebP", flush=True)
    manifest = {
        "source": "the user's PPTX originals, audience label removed",
        "rendering": "full-frame raster images with metric-compatible fonts",
        "pages": {f"{id:02d}": count for id, count in COUNTS.items()},
        "format": "webp",
        "width": 1920,
        "font_substitutions": {
            "Calibri": "Carlito",
            "Cambria": "Caladea",
            "Courier New": "Liberation Mono"
        },
    }
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"DONE {slides_rendered} slides; {total_bytes // (1024*1024)} MiB image data", flush=True)

if __name__ == "__main__":
    main()
