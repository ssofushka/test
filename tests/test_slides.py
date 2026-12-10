"""Verify published slide viewer uses rasterized original slide frames."""
from __future__ import annotations
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COUNTS = {1:32, 2:19, 3:19, 4:17, 5:9, 6:18, 7:17, 8:18, 9:18,
          10:19, 11:21, 12:20, 13:16}

class PublishedSlides(unittest.TestCase):
    def test_slide_controls_and_fidelity(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for marker in ('slidePath(id,n)', 'slide-stage', 'slideImage',
                       'data-fullscreen', 'data-page-to', 'slide-thumbs',
                       'Скачать PPTX'):
            self.assertIn(marker, html, marker)
        self.assertIn('.webp', html)
        self.assertNotIn('.pdf#page=', html)
        self.assertNotIn('Скачать оригинальную презентацию PPTX', html)

    def test_complete_frame_manifest_when_rendered(self):
        manifest = ROOT / "slides" / "manifest.json"
        if not manifest.is_file():
            self.skipTest("Slide images are being published by the renderer workflow")
        info = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(info["format"], "webp")
        self.assertEqual(info["width"], 1920)
        self.assertEqual(sum(COUNTS.values()), 243)
        for lesson, count in COUNTS.items():
            name = f"{lesson:02d}"
            self.assertEqual(info["pages"][name], count)
            images = sorted((ROOT / "slides" / name).glob("*.webp"))
            self.assertEqual(len(images), count)
            for i, image in enumerate(images, start=1):
                self.assertEqual(image.name, f"{i:03d}.webp")
                data = image.read_bytes()
                self.assertGreater(len(data), 500)
                self.assertEqual(data[:4], b"RIFF")
                self.assertEqual(data[8:12], b"WEBP")
        self.assertEqual(
            len(list((ROOT / "slides").rglob("*.webp"))), 243
        )

    def test_no_reflowed_presentation_pdfs(self):
        self.assertFalse(list((ROOT / "slides").rglob("*.pdf")))

if __name__ == "__main__":
    unittest.main()
