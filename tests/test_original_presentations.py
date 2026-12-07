"""Verify the publication manifest and preservation of original presentation decks."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.install_materials import find_file, PAGES
from scripts.prepare_materials import clean_text

ROOT=Path(__file__).resolve().parents[1]
COURSE=json.loads((ROOT/"public/data/course.json").read_text("utf-8"))

class OriginalPresentationTests(unittest.TestCase):
    def test_exact_presentation_mapping(self):
        names=[lesson["source"]["presentation"] for lesson in COURSE["lessons"]]
        self.assertEqual(len(names),13)
        self.assertEqual(len(set(names)),13)
        self.assertTrue(all(name.endswith(".pptx") for name in names))
        self.assertEqual(set(PAGES),set(range(1,14)))
        self.assertEqual(PAGES[1],32)
        self.assertEqual(PAGES[13],16)

    def test_uploaded_duplicate_suffixes_are_matched(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/"Тема-1_Презентация_LibreOffice(1).pptx"
            source.write_bytes(b"test")
            found=find_file(root,"Тема-1_Презентация_LibreOffice.pptx")
            self.assertEqual(found,source)
            self.assertIsNone(find_file(root,"Тема-2_Презентация_LibreOffice.pptx"))

    def test_remove_grade_from_publication_copy(self):
        self.assertNotIn("10 КЛАСС",clean_text("ИНФОРМАТИКА · 10 КЛАСС · LIBREOFFICE CALC"))
        self.assertNotIn("1 0 К Л А С С",clean_text("ИНФОРМАТИКА · 1 0 К Л А С С · LIBREOFFICE CALC"))
        self.assertEqual(clean_text("Успеваемость 10А и 10Б"),"Успеваемость 10А и 10Б")

if __name__=="__main__":
    unittest.main()
