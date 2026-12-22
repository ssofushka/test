"""Verify all original PowerPoint files and ready-to-view slide previews."""
import hashlib
import json
import re
import struct
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COUNTS = dict(zip(range(1,14), (32,19,19,17,9,18,17,18,18,19,21,20,16)))

class PresentationPublicationTests(unittest.TestCase):
    def test_slide_controls_and_source(self):
        html = (ROOT / "index.html").read_text("utf-8")
        for marker in ("slidePath(id,n)", "slide-stage", "slideImage",
                       "data-fullscreen", "data-page-to", "Скачать PPTX",
                       "slides/preview/", ".png"):
            self.assertIn(marker, html)
        self.assertNotIn("slides/powerpoint/", html)
        self.assertNotIn("с установленным Microsoft PowerPoint", html)
        self.assertNotIn("render_all()", (ROOT / "start_demo.py").read_text("utf-8"))

    def test_all_originals_and_preview_pages(self):
        manifest = json.loads((ROOT / "slides/preview/manifest.json").read_text("utf-8"))
        self.assertEqual(len(COUNTS), 13)
        self.assertEqual(sum(COUNTS.values()), 243)
        self.assertEqual(len(manifest["lessons"]), 13)
        for lesson, count in COUNTS.items():
            key = f"{lesson:02}"
            src = ROOT / "pptx" / f"{key}.pptx"
            with self.subTest(lesson=lesson):
                self.assertEqual(manifest["lessons"][key]["pages"], count)
                self.assertEqual(manifest["lessons"][key]["sha256"], hashlib.sha256(src.read_bytes()).hexdigest())
                with zipfile.ZipFile(src) as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(sum(bool(re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", name))
                                         for name in z.namelist()), count)
                    self.assertIn("10 КЛАСС", z.read("ppt/slides/slide1.xml").decode("utf-8"))
                folder = ROOT / "slides" / "preview" / key
                self.assertEqual(sorted(p.name for p in folder.glob("*.png")),
                                 [f"{i:03}.png" for i in range(1, count+1)])
                for image in folder.glob("*.png"):
                    header = image.read_bytes()[:24]
                    self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n", image)
                    width, height = struct.unpack(">II", header[16:24])
                    self.assertGreaterEqual(width, 1200, image)
                    self.assertAlmostEqual(width/height, 16/9, delta=.01, msg=str(image))

if __name__ == "__main__":
    unittest.main()
