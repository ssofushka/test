"""Presentation publishing must preserve original PPTX and avoid distorted previews."""
import json
import re
import unittest
import zipfile
from pathlib import Path
from scripts.export_powerpoint_slides import COUNTS, validate_pngs, validate_pptx

ROOT=Path(__file__).resolve().parents[1]

class PresentationPublicationTests(unittest.TestCase):
    def test_slide_controls_and_fidelity(self):
        html=(ROOT/"index.html").read_text("utf-8")
        for marker in ("slidePath(id,n)","slide-stage","slideImage",
                       "data-fullscreen","data-page-to","Скачать PPTX"):
            self.assertIn(marker,html)
        self.assertIn("slides/powerpoint/",html)
        self.assertIn(".png",html)
        self.assertNotIn(".webp",html)
        self.assertNotIn("pdf#page=",html)

    def test_exact_pptx_archives_remain_untouched(self):
        self.assertEqual(len(COUNTS),13)
        self.assertEqual(sum(COUNTS.values()),243)
        for lesson,count in COUNTS.items():
            src=ROOT/"pptx"/f"{lesson:02}.pptx"
            self.assertTrue(src.is_file(),str(src))
            validate_pptx(src,count)
            with zipfile.ZipFile(src) as z:
                self.assertIn("[Content_Types].xml",z.namelist())

    def test_powerpoint_export_only_if_present(self):
        manifest=ROOT/"slides"/"powerpoint"/"manifest.json"
        if not manifest.is_file():
            self.assertFalse(list((ROOT/"slides").rglob("powerpoint/**/*.png")))
            return
        data=json.loads(manifest.read_text("utf-8"))
        self.assertEqual(data["renderer"],"Microsoft PowerPoint")
        for lesson,count in COUNTS.items():
            folder=ROOT/"slides"/"powerpoint"/f"{lesson:02}"
            validate_pngs(folder,count)

    def test_lost_layout_converters_not_used_by_browser(self):
        html=(ROOT/"index.html").read_text("utf-8")
        self.assertNotIn('src="slides/01/001.webp"',html)
        self.assertNotIn("LibreOffice PDF",html)

if __name__=="__main__":
    unittest.main()
