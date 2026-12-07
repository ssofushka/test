"""Smoke tests for source-based curriculum data."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "public" / "data"


def read_json(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class CurriculumTest(unittest.TestCase):
    def test_all_topics_present(self):
        course = read_json("course.json")
        self.assertEqual([x["id"] for x in course["lessons"]], list(range(1, 14)))
        for lesson in course["lessons"]:
            self.assertTrue(lesson["source"]["presentation"])
            self.assertEqual(lesson["sections"], ["Теория", "Видео", "Практика", "Проверка"])

    def test_quizzes_have_valid_correct_answers(self):
        quizzes = read_json("quizzes.json")
        self.assertEqual(set(quizzes), {str(i) for i in range(1, 14)})
        self.assertGreaterEqual(sum(len(items) for items in quizzes.values()), 50)
        for key, items in quizzes.items():
            self.assertTrue(items, f"Topic {key} has no questions")
            for prompt, choices, answer in items:
                self.assertTrue(prompt)
                self.assertGreaterEqual(len(choices), 2)
                self.assertTrue(0 <= answer < len(choices))

    def test_source_previews_for_recent_lessons(self):
        slide_text = read_json("slide-text.json")
        slide_text["9"] = read_json("slides-09.json")
        self.assertEqual(set(slide_text), {str(i) for i in range(6, 14)})
        for key, pages in slide_text.items():
            self.assertGreaterEqual(len(pages), 12, f"Topic {key} incomplete")
            self.assertTrue(all(isinstance(x, str) and x.strip() for x in pages))
        assignments = {}
        for basename in ("practice-text-06-07.json", "practice-text-08-09.json",
                         "practice-text-10-11.json", "practice-text-12-13.json"):
            assignments.update(read_json(basename))
        self.assertEqual({key for key in assignments if key.isdigit()}, {str(i) for i in range(6, 14)})
        self.assertIn("13-topics", assignments)
        self.assertTrue(all(all(isinstance(p, str) and p for p in doc)
                            for doc in assignments.values()))


if __name__ == "__main__":
    unittest.main()
