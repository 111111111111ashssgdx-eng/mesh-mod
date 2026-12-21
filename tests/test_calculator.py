import unittest

from decimal import Decimal

from aurum.grade_calculator import (
    weighted_average,
    grades_needed,
    outcome_matrix,
    grade_label,
)


class CalculatorTests(unittest.TestCase):

    def test_weighted_average(self):
        result = weighted_average([
            (5, 3),
            (3, 1),
        ])

        self.assertEqual(result, Decimal("4.5"))

    def test_empty(self):
        self.assertIsNone(weighted_average([]))

    def test_goal(self):
        self.assertEqual(
            grades_needed([(4, 1)], 4.5),
            1,
        )

    def test_goal_already_met(self):
        self.assertEqual(
            grades_needed([(5, 1)], 4.5),
            0,
        )

    def test_impossible_goal(self):
        self.assertIsNone(
            grades_needed([(3, 1)], 5, 5, 1)
        )

    def test_invalid_weight(self):
        with self.assertRaises(ValueError):
            weighted_average([(4, 0)])

    def test_invalid_mark(self):
        with self.assertRaises(ValueError):
            weighted_average([(6, 1)])

    def test_matrix(self):
        self.assertEqual(
            len(outcome_matrix([(4, 1)])),
            9,
        )

    def test_subscript(self):
        self.assertEqual(
            grade_label(5, 2),
            "5₂",
        )


if __name__ == "__main__":
    unittest.main()
