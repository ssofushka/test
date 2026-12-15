"""Curriculum coverage and correctness of all hands-on lesson missions."""
import unittest
from course_exercises import FORMULAS, MATCHES, SEQUENCES, NUMBERS, task_set, public_tasks, solution, grade


class ExerciseBankTests(unittest.TestCase):
    def test_all_thirteen_topics_have_distinct_handson_missions(self):
        self.assertEqual(set(FORMULAS),set(range(1,14)))
        self.assertEqual(set(MATCHES),set(range(1,14)))
        self.assertEqual(set(SEQUENCES),set(range(1,14)))
        total=0
        for lesson in range(1,14):
            tasks=task_set(lesson)
            total+=len(tasks)
            modes={task["mode"] for task in tasks}
            self.assertTrue({"formula","sequence","pairs"}<=modes)
            seen={task["id"] for task in tasks}
            self.assertEqual(len(seen),len(tasks))
            public=public_tasks(lesson)
            self.assertEqual(len(public),len(tasks))
            for task in public:
                self.assertNotIn("solution",task)
                self.assertNotIn("answer",task)
                self.assertNotIn("explanation",task)
                if task["mode"]=="sequence":
                    self.assertNotEqual(
                        [piece["id"] for piece in task["steps"]],
                        list(range(len(task["steps"])))
                    )
                if task["mode"]=="formula":
                    self.assertNotEqual(
                        [piece["id"] for piece in task["pieces"]],
                        list(range(len(task["pieces"])))
                    )
            answers={task["id"]:solution(task) for task in tasks}
            outcome=grade(lesson,answers)
            self.assertEqual(outcome["score"],len(tasks),f"Lesson {lesson}")
            self.assertEqual(outcome["percent"],100)
            incorrect=grade(lesson,{})
            self.assertEqual(incorrect["score"],0)
        self.assertGreaterEqual(total,45)

if __name__=="__main__":
    unittest.main()
