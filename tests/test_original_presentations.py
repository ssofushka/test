"""Verify the publication manifest and preservation of original presentation decks."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.install_materials import find_file, PAGES
from scripts.prepare_materials import clean_text, rewrite_office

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


    def test_pptx_sanitizer_preserves_other_slide_data(self):
        drawing="http://schemas.openxmlformats.org/drawingml/2006/main"
        slide="http://schemas.openxmlformats.org/presentationml/2006/main"
        xml=(
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<p:sld xmlns:p="{slide}" xmlns:a="{drawing}"><p:cSld><p:spTree>'
            '<p:sp><p:txBody><a:p><a:r>'
            '<a:t>ИНФОРМАТИКА · 10 КЛАСС · LIBREOFFICE CALC</a:t>'
            '</a:r></a:p><a:p><a:r>'
            '<a:t>Сравнение успеваемости 10А и 10Б</a:t>'
            '</a:r></a:p></p:txBody></p:sp>'
            '</p:spTree></p:cSld></p:sld>'
        )
        with tempfile.TemporaryDirectory() as folder:
            original=Path(folder)/"original.pptx"
            clean=Path(folder)/"clean.pptx"
            with zipfile.ZipFile(original,"w") as archive:
                archive.writestr("ppt/slides/slide1.xml",xml)
            edits=rewrite_office(original,clean,"pptx")
            self.assertGreater(edits,0)
            with zipfile.ZipFile(clean) as archive:
                output=archive.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertNotIn("10 КЛАСС",output)
            self.assertIn("10А и 10Б",output)

    def test_remove_grade_from_publication_copy(self):
        self.assertNotIn("10 КЛАСС",clean_text("ИНФОРМАТИКА · 10 КЛАСС · LIBREOFFICE CALC"))
        self.assertNotIn("1 0 К Л А С С",clean_text("ИНФОРМАТИКА · 1 0 К Л А С С · LIBREOFFICE CALC"))
        self.assertEqual(clean_text("Успеваемость 10А и 10Б"),"Успеваемость 10А и 10Б")

if __name__=="__main__":
    unittest.main()
