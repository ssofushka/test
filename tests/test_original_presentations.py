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


    def test_all_new_upload_names_map_to_right_lessons(self):
        incoming=[
            "Тема-1_Презентация_LibreOffice(1).pptx",
            "Тема-2_Презентация_LibreOffice.pptx",
            "Тема-3_Презентация_LibreOffice.pptx",
            "Тема-4_Презентация_LibreOffice.pptx",
            "Тема-5_Презентация_LibreOffice.pptx",
            "Тема-6_Презентация_LibreOffice(2).pptx",
            "Тема-7_Презентация_LibreOffice(1).pptx",
            "Тема-8_Презентация_LibreOffice(1).pptx",
            "Темы-9-10_Презентация_LibreOffice(1).pptx",
            "Урок-1_Статистика-и-тепловая-карта(1).pptx",
            "Урок-2_Сводные-таблицы-и-фильтры(1).pptx",
            "Урок-3_Диаграммы-и-дашборд(1).pptx",
            "Урок-4_Проект-Дашборд_условия-и-критерии(1).pptx",
        ]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in incoming:
                (root/name).write_bytes(b"example")
            for number, lesson in enumerate(COURSE["lessons"], 1):
                matched=find_file(root,lesson["source"]["presentation"])
                self.assertIsNotNone(matched,f"Missing source for lesson {number}")
                self.assertEqual(matched.name,incoming[number-1])

    def test_remove_grade_from_publication_copy(self):
        self.assertNotIn("10 КЛАСС",clean_text("ИНФОРМАТИКА · 10 КЛАСС · LIBREOFFICE CALC"))
        self.assertNotIn("1 0 К Л А С С",clean_text("ИНФОРМАТИКА · 1 0 К Л А С С · LIBREOFFICE CALC"))
        self.assertEqual(clean_text("Успеваемость 10А и 10Б"),"Успеваемость 10А и 10Б")

if __name__=="__main__":
    unittest.main()
