"""Tests for shared repeat planning through its public interface."""

from __future__ import annotations

import unittest
from typing import Any, cast

from skill_repeats import (
    PlannedRepeat,
    RepeatPlan,
    RepeatPlanError,
    parse_positive_count,
    plan_repeats,
    validate_positive_count,
)


class PositiveCountTest(unittest.TestCase):
    def test_parse_positive_count_accepts_positive_integers(self) -> None:
        for text, expected in (("1", 1), ("2", 2), ("17", 17)):
            with self.subTest(text=text):
                self.assertEqual(parse_positive_count(text), expected)

    def test_parse_positive_count_rejects_non_integers(self) -> None:
        for text in ("many", "1.5", ""):
            with self.subTest(text=text):
                with self.assertRaises(RepeatPlanError) as caught:
                    parse_positive_count(text)

                self.assertIn("integer", str(caught.exception))

    def test_parse_positive_count_rejects_non_positive_integers(self) -> None:
        for text in ("0", "-1"):
            with self.subTest(text=text):
                with self.assertRaises(RepeatPlanError) as caught:
                    parse_positive_count(text)

                self.assertIn("greater than zero", str(caught.exception))

    def test_validate_positive_count_accepts_positive_integers(self) -> None:
        self.assertEqual(validate_positive_count(1), 1)
        self.assertEqual(validate_positive_count(9), 9)

    def test_validate_positive_count_rejects_non_whole_numbers(self) -> None:
        for value in (True, False, 1.5, "2"):
            with self.subTest(value=value):
                with self.assertRaises(RepeatPlanError) as caught:
                    validate_positive_count(cast(Any, value))

                self.assertIn("integer", str(caught.exception))

    def test_validate_positive_count_rejects_non_positive_integers(self) -> None:
        for value in (0, -1):
            with self.subTest(value=value):
                with self.assertRaises(RepeatPlanError) as caught:
                    validate_positive_count(value)

                self.assertIn("greater than zero", str(caught.exception))

    def test_validate_positive_count_names_the_invalid_count(self) -> None:
        with self.assertRaises(RepeatPlanError) as caught:
            validate_positive_count(0, name="repeats")

        self.assertEqual(str(caught.exception), "repeats must be greater than zero")


class PlanOrderingTest(unittest.TestCase):
    def test_plan_expands_cases_then_repeats_with_directory_names(self) -> None:
        plan = plan_repeats(["alpha", "beta"], repeats=3)

        self.assertEqual(
            plan,
            RepeatPlan(
                entries=(
                    PlannedRepeat("alpha", 1, "alpha"),
                    PlannedRepeat("alpha", 2, "alpha-2"),
                    PlannedRepeat("alpha", 3, "alpha-3"),
                    PlannedRepeat("beta", 1, "beta"),
                    PlannedRepeat("beta", 2, "beta-2"),
                    PlannedRepeat("beta", 3, "beta-3"),
                ),
                workers=1,
            ),
        )

    def test_single_repeat_keeps_unsuffixed_directory_names(self) -> None:
        plan = plan_repeats(["alpha", "beta"])

        self.assertEqual(
            plan.entries,
            (
                PlannedRepeat("alpha", 1, "alpha"),
                PlannedRepeat("beta", 1, "beta"),
            ),
        )


class WorkerCountTest(unittest.TestCase):
    def test_jobs_mode_uses_the_requested_jobs_value(self) -> None:
        plan = plan_repeats(["alpha", "beta"], repeats=3, jobs=4)

        self.assertEqual(plan.workers, 4)

    def test_default_jobs_runs_one_worker(self) -> None:
        plan = plan_repeats(["alpha", "beta"], repeats=3)

        self.assertEqual(plan.workers, 1)

    def test_parallel_mode_uses_cases_times_repeats(self) -> None:
        plan = plan_repeats(["alpha", "beta"], repeats=3, parallel=True)

        self.assertEqual(plan.workers, 6)

    def test_parallel_mode_accepts_the_default_jobs_value(self) -> None:
        plan = plan_repeats(["alpha"], repeats=2, jobs=1, parallel=True)

        self.assertEqual(plan.workers, 2)

    def test_parallel_mode_rejects_empty_cases_as_non_positive_workers(self) -> None:
        with self.assertRaises(RepeatPlanError) as caught:
            plan_repeats([], repeats=2, parallel=True)

        self.assertIn("workers", str(caught.exception))
        self.assertIn("greater than zero", str(caught.exception))

    def test_parallel_mode_rejects_a_non_default_jobs_value(self) -> None:
        with self.assertRaises(RepeatPlanError) as caught:
            plan_repeats(["alpha"], repeats=2, jobs=2, parallel=True)

        self.assertIn("parallel", str(caught.exception))
        self.assertIn("jobs", str(caught.exception))

    def test_plan_rejects_non_positive_repeats(self) -> None:
        for value in (0, -1):
            with self.subTest(value=value):
                with self.assertRaises(RepeatPlanError) as caught:
                    plan_repeats(["alpha"], repeats=value)

                self.assertIn("repeats", str(caught.exception))
                self.assertIn("greater than zero", str(caught.exception))

    def test_plan_rejects_non_positive_jobs(self) -> None:
        for value in (0, -1):
            with self.subTest(value=value):
                with self.assertRaises(RepeatPlanError) as caught:
                    plan_repeats(["alpha"], jobs=value)

                self.assertIn("jobs", str(caught.exception))
                self.assertIn("greater than zero", str(caught.exception))


class CollisionTest(unittest.TestCase):
    def test_generated_directory_name_collision_is_rejected_with_shared_message(
        self,
    ) -> None:
        with self.assertRaises(RepeatPlanError) as caught:
            plan_repeats(["first", "first-2"], repeats=2)

        self.assertEqual(
            str(caught.exception),
            "generated directory names collide: first-2; "
            "rename case IDs so no ID is another ID plus a repeat suffix",
        )

    def test_collision_message_sorts_every_colliding_name(self) -> None:
        with self.assertRaises(RepeatPlanError) as caught:
            plan_repeats(["a", "a-2", "a-2-2"], repeats=2)

        self.assertEqual(
            str(caught.exception),
            "generated directory names collide: a-2, a-2-2; "
            "rename case IDs so no ID is another ID plus a repeat suffix",
        )

    def test_repeat_suffix_named_cases_do_not_collide_without_repeats(self) -> None:
        plan = plan_repeats(["first", "first-2"])

        self.assertEqual(
            [entry.directory_name for entry in plan.entries],
            ["first", "first-2"],
        )


if __name__ == "__main__":
    unittest.main()
