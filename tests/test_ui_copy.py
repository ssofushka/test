"""Prevent explanatory site copy and old multiple-choice/retry UI from returning."""
import re
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
class SitePresentationTests(unittest.TestCase):
    def test_clean_site_copy(self):
        teacher=(ROOT/"teacher.html").read_text("utf-8")
        student=(ROOT/"index.html").read_text("utf-8")
        forbidden=(
            "В теме 13 нет образца готовой работы.",
            "Образцы не показываются на ученических страницах.",
            "Преподаватель назначает уникальный логин",
            "· только преподавателю",
        )
        for phrase in forbidden:
            self.assertNotIn(phrase,teacher)
            self.assertNotIn(phrase,student)

    def test_header_alignment_and_navigation(self):
        html=(ROOT/"index.html").read_text("utf-8")
        self.assertIn('class="top-left"',html)
        self.assertIn('class="top-right"',html)
        self.assertIn('class="top-course-title"',html)
        start=html.index('<header class="top">')
        end=html.index('</header>',start)
        header=html[start:end]
        self.assertLess(header.index('id="brandHome"'),header.index('id="sidebarToggle"'))
        self.assertLess(header.index('id="accountLink"'),header.index('id="homeButton"'))
        self.assertIn('class="toggle-sidebar"',header)

    def test_one_shot_interactive_ui(self):
        script=(ROOT/"interactive.js").read_text("utf-8")
        self.assertIn('"api/exercises/"+course+"/check"',script)
        self.assertIn('checked[task.id]',script)
        self.assertNotIn('data-retry',script)
        self.assertNotIn('Пройти ещё раз',script)
        self.assertIn('Ответ проверен и сохранён',script)

    def test_original_powerpoint_and_bundled_preview(self):
        html=(ROOT/"index.html").read_text("utf-8")
        self.assertIn('slides/preview/',html)
        self.assertNotIn('.webp',html)
        self.assertIn('pptx/',html)

if __name__=="__main__":
    unittest.main()
